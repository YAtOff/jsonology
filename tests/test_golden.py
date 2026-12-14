"""Table-driven golden tests: the confirmed spec as executable cases.

Expression strings are raw JSON text (which exercises the string-input path);
path strings exercise the ``$.`` carve-out.
"""

import pytest

from jsonology import evaluate

# (expression, data, expected)
CASES = [
    # -- literals ---------------------------------------------------------------
    ("5", {}, 5),
    ("5.5", {}, 5.5),
    ("-3", {}, -3),
    ("true", {}, True),
    ("false", {}, False),
    ("null", {}, None),
    ('"edit"', {}, "edit"),
    # -- paths ------------------------------------------------------------------
    ("$.operation", {"operation": "edit"}, "edit"),
    ("$.user.address.city", {"user": {"address": {"city": "Sofia"}}}, "Sofia"),
    ("$.user.address.country", {"user": {"address": {"city": "Sofia"}}}, None),  # missing -> null
    ("$.items.0", {"items": ["a", "b"]}, "a"),
    ("$.items.1", {"items": ["a", "b"]}, "b"),
    ("$.items.5", {"items": ["a", "b"]}, None),  # out of range -> null
    ("$.items.-1", {"items": ["a", "b"]}, None),  # no negative indexing
    ("$.items.²", {"items": ["a", "b"]}, None),  # superscript is not a decimal index
    ("$.items.١", {"items": ["a", "b"]}, "b"),  # noqa: RUF001 — any Unicode decimal digit indexes
    ("$.a.b", {"a": 5}, None),  # descending into a scalar -> null
    ("$.flag.on", {"flag": True}, None),  # bool is a scalar, not a mapping
    ("$", {"a": 1}, {"a": 1}),  # bare $ -> the whole context
    ("$.0", ["a", "b"], "a"),  # list-rooted context
    # -- equality: strict, no coercion ------------------------------------------
    ('{"==": ["$.operation", "edit"]}', {"operation": "edit"}, True),
    ('{"==": ["$.operation", "edit"]}', {"operation": "delete"}, False),
    ('{"!=": ["$.operation", "edit"]}', {"operation": "delete"}, True),
    ('{"==": [5, 5.0]}', {}, True),  # int/float unify
    ('{"==": ["5", 5]}', {}, False),
    ('{"!=": ["5", 5]}', {}, True),
    ('{"==": [null, null]}', {}, True),
    ('{"==": ["$.missing", null]}', {}, True),  # the "is unset" idiom
    ('{"!=": ["$.missing", "edit"]}', {}, True),
    ('{"==": [true, 1]}', {}, False),  # bool is a distinct type
    ('{"==": [false, 0]}', {}, False),
    # deep equality via paths (the grammar has no array/object literals)
    ('{"==": ["$.a", "$.b"]}', {"a": [], "b": []}, True),
    ('{"==": ["$.a", "$.b"]}', {"a": {}, "b": {}}, True),
    ('{"==": ["$.a", "$.b"]}', {"a": ["a", True], "b": ["a", 1]}, False),  # bool != int, deeply
    ('{"==": ["$.a", "$.b"]}', {"a": ["a", 1], "b": ["a", 1.0]}, True),
    ('{"==": ["$.a", "$.b"]}', {"a": {"a": 1}, "b": {"a": 1.0}}, True),
    ('{"==": ["$.a", "$.b"]}', {"a": {"a": True}, "b": {"a": 1}}, False),
    ('{"==": ["$.a", "$.b"]}', {"a": [1], "b": [1, 2]}, False),
    ('{"==": ["$.tags", "$.want"]}', {"tags": ["a", "b"], "want": ["a", "b"]}, True),
    # -- ordering: numbers and strings only, same type ---------------------------
    ('{"<": [1, 2]}', {}, True),
    ('{"<": [2, 1]}', {}, False),
    ('{"<=": [2, 2]}', {}, True),
    ('{"<=": [5, 5.0]}', {}, True),
    ('{">": [2, 1]}', {}, True),
    ('{">=": [1, 2]}', {}, False),
    ('{">=": ["$.score", 90]}', {"score": 90}, True),
    ('{"<": ["abc", "abd"]}', {}, True),  # lexicographic
    ('{"<": ["10", "9"]}', {}, True),  # string ordering, not numeric
    ('{"<": [5, 5.0]}', {}, False),
    # -- regex match: =~ and !~, re.search, strict booleans ----------------------
    ('{"=~": ["hello world", "world"]}', {}, True),  # substring search
    ('{"=~": ["hello world", "xyz"]}', {}, False),
    ('{"=~": ["hello", "^hel"]}', {}, True),  # match at index 0 is True (not 0)
    ('{"=~": ["hello", "^hello$"]}', {}, True),
    ('{"=~": ["hello world", "^hello$"]}', {}, False),
    ('{"=~": ["", ""]}', {}, True),
    ('{"=~": ["abc", ""]}', {}, True),
    ('{"=~": ["", "."]}', {}, False),
    ('{"=~": ["Hello", "(?i)hello"]}', {}, True),  # inline flags
    ('{"=~": ["a\\nb", "(?s)a.b"]}', {}, True),
    (
        '{"=~": ["$.email", "^[^@]+@example\\\\.com$"]}',
        {"email": "ada@example.com"},
        True,
    ),
    (
        '{"=~": ["$.email", "^[^@]+@example\\\\.com$"]}',
        {"email": "ada@other.org"},
        False,
    ),
    (
        '{"=~": ["$.text", "$.pattern"]}',
        {"text": "order-42", "pattern": r"^order-\d+$"},
        True,
    ),
    ('{"!~": ["hello world", "world"]}', {}, False),
    ('{"!~": ["hello world", "xyz"]}', {}, True),
    ('{"!~": ["Hello", "(?i)hello"]}', {}, False),
    ('{"!~": ["$.code", "^ERR-"]}', {"code": "OK-200"}, True),
    (
        '{"and": [{"!=": ["$.email", null]}, {"=~": ["$.email", "@example\\\\.com$"]}]}',
        {},
        False,
    ),  # short-circuit guards missing path before =~
    (
        '{"if": [{"=~": ["$.path", "^/api/"]}, "api", "web"]}',
        {"path": "/api/v1/users"},
        "api",
    ),
    # -- if: lazy, strict 3-arity, truthiness per table --------------------------
    ('{"if": [true, "yes", "no"]}', {}, "yes"),
    ('{"if": [false, "yes", "no"]}', {}, "no"),
    ('{"if": ["$.flag", "y", "n"]}', {}, "n"),  # missing -> falsy
    ('{"if": ["$.flag", "y", "n"]}', {"flag": "x"}, "y"),
    ('{"if": ["$.flag", "y", "n"]}', {"flag": 0}, "n"),
    ('{"if": ["$.flag", "y", "n"]}', {"flag": ""}, "n"),
    ('{"if": ["$.flag", "y", "n"]}', {"flag": []}, "n"),
    ('{"if": ["$.flag", "y", "n"]}', {"flag": {}}, "n"),
    ('{"if": ["$.flag", "y", "n"]}', {"flag": [0]}, "y"),  # non-empty list is truthy
    ('{"if": ["$.flag", "y", "n"]}', {"flag": "0"}, "y"),  # non-empty string is truthy
    ('{"if": ["$.flag", "y", "n"]}', {"flag": -1}, "y"),
    ('{"if": [{"==": ["$.operation", "edit"]}, 1, 2]}', {"operation": "edit"}, 1),
    ('{"if": [true, {"if": [false, 1, 2]}, 3]}', {}, 2),  # nesting
    ('{"if": [true, "$.payload", 2]}', {"payload": {"x": 1}}, {"x": 1}),  # object via path
    # -- if laziness: the dead branch is never evaluated -------------------------
    ('{"if": [true, "a", {"<": [null, 1]}]}', {}, "a"),
    ('{"if": [false, {"<": [null, 1]}, "b"]}', {}, "b"),
    ('{"if": [true, 1, {"frobnicate": [1]}]}', {}, 1),  # dead branches are not even validated
    # -- and / or / not: short-circuit, strict booleans --------------------------
    ('{"and": [true, true]}', {}, True),
    ('{"and": [true, false]}', {}, False),
    ('{"and": [true]}', {}, True),  # n-ary, >= 1
    ('{"and": ["yes", 5]}', {}, True),  # truthiness coercion, strict bool result
    ('{"and": [0, "x"]}', {}, False),
    ('{"and": [false, {"<": [null, 1]}]}', {}, False),  # short-circuit skips the error
    (
        '{"and": [{"==": ["$.user.role", "admin"]}, {">=": ["$.user.age", 18]}]}',
        {"user": {"role": "admin", "age": 21}},
        True,
    ),
    (
        '{"and": [{"==": ["$.user.role", "admin"]}, {">=": ["$.user.age", 18]}]}',
        {"user": {"role": "admin", "age": 15}},
        False,
    ),
    ('{"or": [false, "x"]}', {}, True),
    ('{"or": [0, ""]}', {}, False),
    ('{"or": [true, {"<": [null, 1]}]}', {}, True),  # short-circuit
    ('{"or": [false, false]}', {}, False),
    ('{"or": [{"==": ["$.a", 1]}, {"==": ["$.b", 2]}]}', {"a": 9, "b": 2}, True),
    ('{"not": [true]}', {}, False),
    ('{"not": [""]}', {}, True),
    ('{"not": [0]}', {}, True),
    ('{"not": ["$.missing"]}', {}, True),
    ('{"not": ["$.a"]}', {"a": [0]}, False),
    ('{"if": [{"not": ["$.banned"]}, "serve", "block"]}', {"banned": False}, "serve"),
    ('{"not": [{"not": ["x"]}]}', {}, True),  # composition: not(not(x)) == truthy(x)
]


@pytest.mark.parametrize(("expression", "data", "expected"), CASES)
def test_golden(expression, data, expected):
    result = evaluate(expression, data)
    if isinstance(expected, bool):
        # `1 == True` in Python; assert identity so a leaked int can never pass.
        assert result is expected
    else:
        assert result == expected
