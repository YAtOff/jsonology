"""Error contract: two exception types, messages carrying operator + subexpression path."""

import pytest

from jsonology import EvaluationError, ExpressionSyntaxError, evaluate

# (expression, data, message regex)
SYNTAX_CASES = [
    ("edit", {}, "not valid JSON"),  # unquoted word is not JSON text
    ("", {}, "not valid JSON"),
    ('{"==": [1]}', {}, "exactly 2 argument"),
    ('{"==": [1, 2, 3]}', {}, "exactly 2 argument"),
    ('{"<=": [1]}', {}, "exactly 2 argument"),
    ('{"=~": ["a"]}', {}, "exactly 2 argument"),
    ('{"=~": ["a", "b", "c"]}', {}, "exactly 2 argument"),
    ('{"!~": []}', {}, "exactly 2 argument"),
    ('{"!~": ["a", "b", "c"]}', {}, "exactly 2 argument"),
    ('{"=~": "a"}', {}, "must be a list"),
    ('{"if": [true, 1]}', {}, "exactly 3 argument"),
    ('{"if": [true, 1, 2, 3]}', {}, "exactly 3 argument"),
    ('{"not": [true, false]}', {}, "exactly 1 argument"),
    ('{"and": []}', {}, "at least 1 argument"),
    ('{"or": []}', {}, "at least 1 argument"),
    ('{"~=": [1, 2]}', {}, "unknown operator '~='"),
    ('{"===": [1, 2]}', {}, "unknown operator"),
    ('{"==": [1, 2], ">": [3, 4]}', {}, "exactly one key"),
    ('{"==": 5}', {}, "must be a list"),
    ('{"==": "x"}', {}, "must be a list"),
    ("[1, 2]", {}, "single-key operator object"),  # bare list parsed from text
    ("[]", {}, "single-key operator object"),
    (["$.a", 1], {}, "single-key operator object"),  # bare list as Python object
    ('{"==": ["$.a", [1, 2]]}', {}, "single-key operator object"),  # no array literals
    ('{"if": [true, {"x": 1}, 2]}', {}, "unknown operator 'x'"),  # no object literals
]


@pytest.mark.parametrize(("expression", "data", "match"), SYNTAX_CASES)
def test_syntax_errors(expression, data, match):
    with pytest.raises(ExpressionSyntaxError, match=match):
        evaluate(expression, data)


def test_syntax_error_reports_subexpression_path():
    # The malformed two-key dict sits at arg 1 of `==`, which is arg 0 of `if`.
    expr = '{"if": [{"==": ["$.a", {"x": 1, "y": 2}]}, 1, 2]}'
    with pytest.raises(ExpressionSyntaxError, match=r"\$\.if\[0\]\.==\[1\]"):
        evaluate(expr, {})


def test_unknown_operator_reports_subexpression_path():
    # cond must be false: a true cond would lazily skip branch 2 entirely.
    expr = '{"if": [false, 1, {"frobnicate": [1]}]}'
    with pytest.raises(ExpressionSyntaxError, match=r"at \$\.if\[2\]"):
        evaluate(expr, {})


def test_too_deep_nesting_is_a_syntax_error():
    expr: object = "x"
    for _ in range(3000):
        expr = {"not": [expr]}
    with pytest.raises(ExpressionSyntaxError, match="too deeply nested"):
        evaluate(expr, {})


# (expression, data, message regex)
EVAL_CASES = [
    ('{"<": [null, 1]}', {}, "ordering"),
    ('{"<": [1, null]}', {}, "ordering"),
    ('{"<=": [null, null]}', {}, "ordering"),
    ('{"<": ["a", 1]}', {}, "ordering"),
    ('{"<": [1, "a"]}', {}, "ordering"),
    ('{">=": [true, 2]}', {}, "ordering"),  # booleans are not orderable
    ('{"<": [true, false]}', {}, "ordering"),
    ('{"<": ["$.missing", 5]}', {}, "ordering"),  # missing -> null -> raises
    ('{"<": ["$.a", "$.b"]}', {"a": [1], "b": [2]}, "ordering"),  # lists are not orderable
    ('{"=~": [null, "a"]}', {}, "regex match requires two strings"),
    ('{"=~": ["a", null]}', {}, "regex match requires two strings"),
    ('{"=~": ["$.missing", "a"]}', {}, "regex match requires two strings"),
    ('{"=~": [123, "123"]}', {}, "regex match requires two strings"),
    ('{"=~": ["123", 123]}', {}, "regex match requires two strings"),
    ('{"=~": [true, "true"]}', {}, "regex match requires two strings"),
    ('{"!~": ["$.missing", "a"]}', {}, "regex match requires two strings"),
    ('{"!~": ["$.a", "x"]}', {"a": ["x"]}, "regex match requires two strings"),
    ('{"=~": ["abc", "["]}', {}, "invalid regex pattern"),
    ('{"=~": ["abc", "*invalid"]}', {}, "invalid regex pattern"),
    ('{"!~": ["abc", "(unclosed"]}', {}, "invalid regex pattern"),
]


@pytest.mark.parametrize(("expression", "data", "match"), EVAL_CASES)
def test_evaluation_errors(expression, data, match):
    with pytest.raises(EvaluationError, match=match):
        evaluate(expression, data)


def test_evaluation_error_names_operator_and_path():
    with pytest.raises(EvaluationError, match=r"'<' .+\(at \$\.if\[2\]\.<"):
        evaluate('{"if": [false, 1, {"<": [null, 1]}]}', {})


def test_regex_error_names_operator_and_path():
    with pytest.raises(EvaluationError, match=r"'=~' .+\(at \$\.if\[2\]\.=~"):
        evaluate('{"if": [false, 1, {"=~": [null, "a"]}]}', {})
    with pytest.raises(EvaluationError, match=r"'!~' .+\(at \$\.and\[1\]\.!~"):
        evaluate('{"and": [true, {"!~": ["abc", "["]}]}', {})


def test_exception_types_are_distinct():
    assert issubclass(ExpressionSyntaxError, Exception)
    assert issubclass(EvaluationError, Exception)
    assert not issubclass(ExpressionSyntaxError, EvaluationError)
    assert not issubclass(EvaluationError, ExpressionSyntaxError)
