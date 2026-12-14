"""Core evaluator for the jsonology expression DSL.

Implements the confirmed spec (see SPEC.md): a strict, tiny JSON DSL with
``$``-rooted paths, six comparisons, regex matching (``=~``/``!~``), a lazy
``if``, and short-circuiting ``and``/``or``/``not``. Two exceptions, and only
two: ``ExpressionSyntaxError`` for malformed expressions, ``EvaluationError``
for undefined operations.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from typing import Any

__all__ = ["EvaluationError", "ExpressionSyntaxError", "evaluate"]


class ExpressionSyntaxError(Exception):
    """The expression is not well-formed: structure, arity, unknown operator, bad JSON text."""


class EvaluationError(Exception):
    """The expression is well-formed but an operation is undefined (e.g. cross-type ordering)."""


_COMPARISONS = {"==", "!=", "<", "<=", ">", ">="}
_REGEX = {"=~", "!~"}
_LOGICAL = {"if", "and", "or", "not"}
_OPERATORS = _COMPARISONS | _REGEX | _LOGICAL

# operator -> (minimum arity, maximum arity); math.inf means "no maximum"
_ARITY: dict[str, tuple[int, float]] = {op: (2, 2) for op in _COMPARISONS | _REGEX}
_ARITY.update({"if": (3, 3), "not": (1, 1), "and": (1, math.inf), "or": (1, math.inf)})


def evaluate(expression: Any, data: Any) -> Any:
    """Evaluate a jsonology expression against ``data``.

    ``expression`` may be an already-parsed Python object or a raw JSON string.
    A string that is ``"$"`` or starts with ``"$."`` is a path, not JSON text;
    any other string is parsed as JSON, and a parse failure raises
    :class:`ExpressionSyntaxError`.

    Neither ``expression`` nor ``data`` is mutated; the function is stateless
    and thread-safe. Raises :class:`ExpressionSyntaxError` for malformed
    expressions and :class:`EvaluationError` for undefined operations
    (ordering across types, with null, or between booleans).
    """
    if isinstance(expression, str) and expression != "$" and not expression.startswith("$."):
        try:
            expression = json.loads(expression)
        except ValueError as exc:
            raise ExpressionSyntaxError(f"expression string is not valid JSON: {exc}") from exc
    try:
        return _eval(expression, data, "$")
    except RecursionError:
        raise ExpressionSyntaxError("expression too deeply nested") from None


def _eval(node: Any, data: Any, path: str) -> Any:
    """Recursively evaluate one expression node, located at ``path`` in the tree."""
    if node is None or isinstance(node, (bool, int, float)):
        return node
    if isinstance(node, str):
        return _resolve_path(node, data) if node == "$" or node.startswith("$.") else node
    if isinstance(node, Mapping):
        if len(node) != 1:
            raise ExpressionSyntaxError(
                f"operator object must have exactly one key, got {len(node)}: "
                f"{_snippet(node)} (at {path})"
            )
        op, args = next(iter(node.items()))
        if op not in _OPERATORS:
            raise ExpressionSyntaxError(f"unknown operator {op!r} (at {path})")
        if not isinstance(args, (list, tuple)):
            raise ExpressionSyntaxError(
                f"arguments of {op!r} must be a list, got {_snippet(args)} (at {path})"
            )
        low, high = _ARITY[op]
        if not low <= len(args) <= high:
            expectation = f"exactly {low}" if low == high else f"at least {low}"
            raise ExpressionSyntaxError(
                f"operator {op!r} takes {expectation} argument(s), got {len(args)} (at {path})"
            )
        if op in _COMPARISONS:
            left = _eval(args[0], data, f"{path}.{op}[0]")
            right = _eval(args[1], data, f"{path}.{op}[1]")
            return _compare(op, left, right, f"{path}.{op}")
        if op in _REGEX:
            left = _eval(args[0], data, f"{path}.{op}[0]")
            right = _eval(args[1], data, f"{path}.{op}[1]")
            return _regex_match(op, left, right, f"{path}.{op}")
        if op == "if":
            branch = 1 if _truthy(_eval(args[0], data, f"{path}.if[0]")) else 2
            return _eval(args[branch], data, f"{path}.if[{branch}]")
        if op in ("and", "or"):
            want_truthy = op == "or"
            for i, arg in enumerate(args):
                if _truthy(_eval(arg, data, f"{path}.{op}[{i}]")) is want_truthy:
                    return want_truthy
            return not want_truthy
        return not _truthy(_eval(args[0], data, f"{path}.not[0]"))
    raise ExpressionSyntaxError(
        f"expression must be a JSON scalar, a '$.'-prefixed path string, or a "
        f"single-key operator object, got {_snippet(node)} (at {path})"
    )


def _resolve_path(path: str, data: Any) -> Any:
    """Resolve a ``$``-rooted path; any missing segment evaluates to None."""
    if path == "$":
        return data
    current = data
    for segment in path[2:].split("."):
        if isinstance(current, Mapping):
            if segment in current:
                current = current[segment]
            else:
                return None
        elif isinstance(current, (list, tuple)):
            # isdecimal, not isdigit: isdigit() admits characters int() rejects
            # (e.g. superscript '²'), which would crash. Decimal digits are
            # exactly the segments int() can parse.
            if segment.isdecimal() and int(segment) < len(current):
                current = current[int(segment)]
            else:
                return None
        else:
            return None
    return current


def _truthy(value: Any) -> bool:
    """Python-style truthiness: false, null, 0, "", [], {} are falsy; else truthy."""
    if value is None or isinstance(value, bool):
        return bool(value)
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, (str, list, tuple, Mapping)):
        return len(value) > 0
    return bool(value)


def _regex_match(op: str, subject: Any, pattern: Any, path: str) -> bool:
    """Return whether ``subject`` matches ``pattern`` (or its negation for ``!~``)."""
    if not isinstance(subject, str) or not isinstance(pattern, str):
        raise EvaluationError(
            f"operator {op!r} is undefined for {_snippet(subject)} and {_snippet(pattern)}: "
            f"regex match requires two strings (at {path})"
        )
    try:
        matched = re.search(pattern, subject) is not None
    except re.error as exc:
        raise EvaluationError(
            f"operator {op!r} received invalid regex pattern {_snippet(pattern)}: "
            f"{exc} (at {path})"
        ) from exc
    return matched if op == "=~" else not matched


def _compare(op: str, left: Any, right: Any, path: str) -> bool:
    if op == "==":
        return _equal(left, right)
    if op == "!=":
        return not _equal(left, right)
    order = _ordered(left, right, op, path)
    if op == "<":
        return order < 0
    if op == "<=":
        return order <= 0
    if op == ">":
        return order > 0
    return order >= 0


def _ordered(left: Any, right: Any, op: str, path: str) -> int:
    """Return -1/0/1 for two numbers or two strings; raise for anything else."""
    if left is None or right is None or isinstance(left, bool) or isinstance(right, bool):
        raise EvaluationError(
            f"operator {op!r} is undefined for {_snippet(left)} and {_snippet(right)}: "
            f"ordering is undefined for booleans and null (at {path})"
        )
    both_numbers = isinstance(left, (int, float)) and isinstance(right, (int, float))
    both_strings = isinstance(left, str) and isinstance(right, str)
    # Out-of-contract, same-type pairs (e.g. two datetimes) fall through to
    # Python semantics. In-contract families that Python would happily order
    # (lists compare lexicographically!) must NOT slip through: arrays,
    # objects, booleans and null always raise.
    both_other = (
        _family(left) == "other" and _family(right) == "other" and type(left) is type(right)
    )
    if not (both_numbers or both_strings or both_other):
        raise EvaluationError(
            f"operator {op!r} is undefined for {_snippet(left)} and {_snippet(right)}: "
            f"ordering requires two numbers or two strings (at {path})"
        )
    try:
        if left < right:
            return -1
        if right < left:
            return 1
        return 0
    except TypeError as exc:
        raise EvaluationError(
            f"operator {op!r} is undefined for {_snippet(left)} and {_snippet(right)}: "
            f"{exc} (at {path})"
        ) from exc


def _family(value: Any) -> str:
    """The JSON type family of a value; ``bool`` is deliberately not ``number``."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (list, tuple)):
        return "array"
    if isinstance(value, Mapping):
        return "object"
    return "other"


def _equal(left: Any, right: Any) -> bool:
    """Strict, deep, structural equality; cross-type (incl. bool vs number) is False."""
    left_family, right_family = _family(left), _family(right)
    if left_family != right_family:
        return False
    if left_family == "array":
        return len(left) == len(right) and all(
            _equal(a, b) for a, b in zip(left, right, strict=True)
        )
    if left_family == "object":
        return left.keys() == right.keys() and all(_equal(v, right[k]) for k, v in left.items())
    if left_family == "other":
        return type(left) is type(right) and bool(left == right)
    return bool(left == right)


def _snippet(value: Any, limit: int = 40) -> str:
    """A short, crash-proof rendering of a value for error messages."""
    try:
        text = json.dumps(value, default=repr)
    except RecursionError:
        return "<deeply nested value>"
    except (TypeError, ValueError):
        text = repr(value)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text
