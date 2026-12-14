"""Property-based tests (Hypothesis): invariants derived from SPEC.md.

Each property restates a clause of the confirmed contract:

- totality: evaluate() only ever escapes with ExpressionSyntaxError or
  EvaluationError — never TypeError/ValueError/RecursionError/…
- paths: resolution matches an independent reference walk of the spec
- equality: reflexive, symmetric, transitive; != is exactly not ==
- ordering: a strict total order (numbers, strings) with consistent ops
- truthiness: if/and/or/not agree with a reference truthiness table
- laziness: dead branches and short-circuited operands never evaluate
- purity: inputs are never mutated; evaluation is deterministic
- input modes: JSON-text input agrees with object input (for non-strings)
"""

import contextlib
import copy
import json
import re

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from jsonology import EvaluationError, ExpressionSyntaxError, evaluate

settings.register_profile(
    "jsonology", deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
settings.load_profile("jsonology")

ERROR_EXPR = {"<": [None, 1]}  # well-formed, always raises EvaluationError
OP_NAMES = ["==", "!=", ">", "<", ">=", "<=", "=~", "!~", "if", "and", "or", "not"]

# --- strategies ----------------------------------------------------------------

json_text = st.text(max_size=8)
literal_text = json_text.filter(lambda s: not s.startswith("$"))

json_scalars = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.floats(allow_nan=False, allow_infinity=False),
    json_text,
)

json_values = st.recursive(
    json_scalars,
    lambda children: st.one_of(
        st.lists(children, max_size=4),
        st.dictionaries(json_text, children, max_size=4),
    ),
    max_leaves=25,
)

# Anything JSON-shaped can be *tried* as an expression: bare lists, dicts with
# unknown operators, wrong arities, non-list arguments, the lot.
opish_keys = st.one_of(
    st.sampled_from([*OP_NAMES, "===", "~", "ifelse", "$.x", ""]),
    st.text(max_size=3),
)

fuzz_exprs = st.recursive(
    json_scalars,
    lambda children: st.one_of(
        st.lists(children, max_size=4),
        st.dictionaries(opish_keys, children, max_size=3),
    ),
    max_leaves=30,
)


def _tupleize(value):
    """Python callers may hand us tuples where JSON has arrays."""
    if isinstance(value, list):
        return tuple(_tupleize(v) for v in value)
    if isinstance(value, dict):
        return {k: _tupleize(v) for k, v in value.items()}
    return value


tuple_exprs = fuzz_exprs.map(_tupleize)

path_segments = st.one_of(
    st.text(st.characters(exclude_characters="."), min_size=1, max_size=3),
    st.integers(min_value=0, max_value=9).map(str),
    st.sampled_from(["²", "١", "٣", ""]),  # noqa: RUF001 — deliberately ambiguous digits
)

paths = st.lists(path_segments, min_size=1, max_size=4).map(
    lambda segs: "$." + ".".join(segs)
)

# --- reference implementations (independent restatements of SPEC.md) -------------


def ref_truthy(value):
    """false, null, 0, '', [], {} are falsy; everything else truthy."""
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, (str, list, tuple, dict)):
        return len(value) > 0
    return bool(value)


def ref_resolve(path, data):
    """Walk a $-rooted path: mapping keys, decimal-indexed lists, else null."""
    if path == "$":
        return data
    node = data
    for segment in path[2:].split("."):
        if isinstance(node, dict):
            if segment in node:
                node = node[segment]
            else:
                return None
        elif isinstance(node, (list, tuple)):
            if segment.isdecimal() and int(segment) < len(node):
                node = node[int(segment)]
            else:
                return None
        else:
            return None
    return node


def _outcome(run):
    """Reduce an evaluate() call to a comparable token."""
    try:
        return ("value", json.dumps(run(), sort_keys=True, default=repr))
    except (ExpressionSyntaxError, EvaluationError) as exc:
        return ("error", type(exc).__name__, str(exc))


# --- totality: the two-exception contract ---------------------------------------


@given(st.one_of(fuzz_exprs, tuple_exprs), json_values)
def test_only_contract_exceptions_escape(expr, data):
    with contextlib.suppress(ExpressionSyntaxError, EvaluationError):
        evaluate(expr, data)  # malformed or undefined, respectively — both fine


# --- paths ----------------------------------------------------------------------


@given(paths, json_values)
def test_path_resolution_matches_reference(path, data):
    assert evaluate(path, data) == ref_resolve(path, data)


@given(json_values)
def test_bare_dollar_is_the_whole_context(data):
    assert evaluate("$", data) is data


# --- literals -------------------------------------------------------------------


@given(st.one_of(st.none(), st.booleans(), st.integers(),
                 st.floats(allow_nan=False, allow_infinity=False), literal_text))
def test_scalar_literals_evaluate_to_themselves(scalar):
    assert evaluate({"if": [True, scalar, None]}, {}) == scalar
    if not isinstance(scalar, str):  # strings go through the JSON-text path
        assert evaluate(scalar, {}) == scalar


# --- equality: reflexive, symmetric, transitive; != is not == --------------------


@given(json_values)
def test_equality_is_reflexive(value):
    data = {"a": value, "b": value}
    assert evaluate({"==": ["$.a", "$.b"]}, data) is True
    assert evaluate({"!=": ["$.a", "$.b"]}, data) is False


@given(json_values, json_values)
def test_equality_is_symmetric_and_neq_negates(x, y):
    data = {"x": x, "y": y}
    eq = evaluate({"==": ["$.x", "$.y"]}, data)
    assert eq is evaluate({"==": ["$.y", "$.x"]}, data)
    assert evaluate({"!=": ["$.x", "$.y"]}, data) is (not eq)


@given(json_values, json_values, json_values)
def test_equality_is_transitive(a, b, c):
    data = {"a": a, "b": b, "c": c}
    if evaluate({"==": ["$.a", "$.b"]}, data) and evaluate({"==": ["$.b", "$.c"]}, data):
        assert evaluate({"==": ["$.a", "$.c"]}, data) is True


# --- ordering: strict total order, mutually consistent operators ------------------

numbers = st.one_of(st.integers(), st.floats(allow_nan=False, allow_infinity=False))


@given(numbers, numbers)
def test_ordering_is_a_total_order_on_numbers(x, y):
    _check_total_order(x, y)


@given(st.text(), st.text())
def test_ordering_is_a_total_order_on_strings(x, y):
    _check_total_order(x, y)


def _check_total_order(x, y):
    data = {"x": x, "y": y}
    lt = evaluate({"<": ["$.x", "$.y"]}, data)
    eq = evaluate({"==": ["$.x", "$.y"]}, data)
    gt = evaluate({">": ["$.x", "$.y"]}, data)
    assert (lt, eq, gt).count(True) == 1  # connexity + antisymmetry
    assert evaluate({"<": ["$.y", "$.x"]}, data) is gt  # flipped operands
    assert evaluate({">": ["$.y", "$.x"]}, data) is lt
    assert evaluate({"<=": ["$.x", "$.y"]}, data) is (lt or eq)
    assert evaluate({">=": ["$.x", "$.y"]}, data) is (gt or eq)


@given(numbers, numbers, numbers)
def test_ordering_is_transitive_on_numbers(a, b, c):
    _check_ordering_transitivity(a, b, c)


@given(st.text(), st.text(), st.text())
def test_ordering_is_transitive_on_strings(a, b, c):
    _check_ordering_transitivity(a, b, c)


def _check_ordering_transitivity(a, b, c):
    data = {"a": a, "b": b, "c": c}
    if evaluate({"<": ["$.a", "$.b"]}, data) and evaluate({"<": ["$.b", "$.c"]}, data):
        assert evaluate({"<": ["$.a", "$.c"]}, data) is True


# --- regex match: =~ and !~ -----------------------------------------------------


@given(st.text(max_size=20), st.text(max_size=10))
def test_regex_literal_substring_and_negation(haystack, needle):
    pattern = re.escape(needle)
    data = {"s": haystack, "p": pattern}
    matched = evaluate({"=~": ["$.s", "$.p"]}, data)
    assert matched is (needle in haystack)
    assert evaluate({"!~": ["$.s", "$.p"]}, data) is (not matched)


@given(st.text(max_size=20), st.text(max_size=10))
def test_regex_negation_and_error_agreement(subject, pattern):
    data = {"s": subject, "p": pattern}
    try:
        matched = evaluate({"=~": ["$.s", "$.p"]}, data)
    except EvaluationError:
        try:
            evaluate({"!~": ["$.s", "$.p"]}, data)
        except EvaluationError:
            pass
        else:
            raise AssertionError("=~ raised EvaluationError but !~ did not") from None
    else:
        assert evaluate({"!~": ["$.s", "$.p"]}, data) is (not matched)


# --- truthiness: if / and / or / not against the reference table ------------------


@given(json_values)
def test_truthiness_matches_reference(value):
    data = {"v": value}
    truthy = ref_truthy(value)
    assert evaluate({"if": ["$.v", "T", "F"]}, data) == ("T" if truthy else "F")
    assert evaluate({"not": ["$.v"]}, data) is (not truthy)
    assert evaluate({"and": ["$.v"]}, data) is truthy
    assert evaluate({"or": ["$.v"]}, data) is truthy
    assert evaluate({"and": ["$.v", "$.v"]}, data) is truthy  # idempotence
    assert evaluate({"or": ["$.v", "$.v"]}, data) is truthy


@given(json_values, json_values)
def test_de_morgan_holds(x, y):
    data = {"x": x, "y": y}
    both = evaluate({"and": ["$.x", "$.y"]}, data)
    either = evaluate({"or": ["$.x", "$.y"]}, data)
    assert evaluate({"not": [{"and": ["$.x", "$.y"]}]}, data) is (not both)
    assert evaluate({"or": [{"not": ["$.x"]}, {"not": ["$.y"]}]}, data) is (not both)
    assert evaluate({"and": [{"not": ["$.x"]}, {"not": ["$.y"]}]}, data) is (not either)


# --- laziness: dead branches never evaluate --------------------------------------


@given(json_values)
def test_if_dead_branch_is_never_evaluated(value):
    data = {"v": value}
    if ref_truthy(value):
        assert evaluate({"if": ["$.v", "T", ERROR_EXPR]}, data) == "T"
    else:
        assert evaluate({"if": ["$.v", ERROR_EXPR, "F"]}, data) == "F"


@given(json_values)
def test_short_circuit_skips_errored_operand(value):
    data = {"v": value}
    if not ref_truthy(value):
        assert evaluate({"and": ["$.v", ERROR_EXPR]}, data) is False
    else:
        assert evaluate({"or": ["$.v", ERROR_EXPR]}, data) is True


# --- purity, determinism, input modes --------------------------------------------


@given(st.one_of(fuzz_exprs, tuple_exprs), json_values)
def test_pure_and_deterministic(expr, data):
    expr_snapshot = copy.deepcopy(expr)
    data_snapshot = copy.deepcopy(data)
    first = _outcome(lambda: evaluate(expr, data))
    assert expr == expr_snapshot
    assert data == data_snapshot
    assert _outcome(lambda: evaluate(expr, data)) == first


@given(fuzz_exprs.filter(lambda e: not isinstance(e, str)), json_values)
def test_json_text_input_agrees_with_object_input(expr, data):
    assert _outcome(lambda: evaluate(json.dumps(expr), data)) == _outcome(
        lambda: evaluate(expr, data)
    )
