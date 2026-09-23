"""String vs. object input: JSON text in, JSON values out, `$.` carve-out."""

import pytest

from jsonology import ExpressionSyntaxError, evaluate


def test_json_text_expression():
    assert evaluate('{"==": ["$.operation", "edit"]}', {"operation": "edit"}) is True


def test_path_string_is_not_parsed_as_json():
    assert evaluate("$.operation", {"operation": "edit"}) == "edit"


def test_bare_dollar_as_text():
    assert evaluate("$", {"a": 1}) == {"a": 1}


def test_quoted_string_literal():
    assert evaluate('"edit"', {}) == "edit"


def test_number_as_text():
    assert evaluate("5", {}) == 5


def test_object_input():
    assert evaluate({"==": ["$.a", 1]}, {"a": 1}) is True


def test_unquoted_word_is_rejected():
    with pytest.raises(ExpressionSyntaxError, match="not valid JSON"):
        evaluate("edit", {})


def test_empty_string_is_rejected():
    with pytest.raises(ExpressionSyntaxError, match="not valid JSON"):
        evaluate("", {})


def test_no_escape_hatch_for_dollar_prefix():
    # A string that starts with `$.` is always a path — there is no literal
    # escape hatch (documented limitation).
    assert evaluate('"$.a"', {"a": 7}) == 7
