"""Purity: evaluate() mutates neither the expression nor the data."""

import copy

from jsonology import evaluate


def test_data_not_mutated():
    data = {"user": {"roles": ["admin"], "age": 21}}
    snapshot = copy.deepcopy(data)
    expr = '{"and": [{"==": ["$.user.roles.0", "admin"]}, {">=": ["$.user.age", 18]}]}'
    assert evaluate(expr, data) is True
    assert data == snapshot


def test_expression_not_mutated():
    expr = {"if": [{"==": ["$.a", 1]}, "$.left", "$.right"]}
    snapshot = copy.deepcopy(expr)
    evaluate(expr, {"a": 1, "left": [1], "right": [2]})
    assert expr == snapshot


def test_repeated_evaluation_is_stable():
    expr = '{"if": [{"==": ["$.n", 1]}, "one", "not one"]}'
    assert [evaluate(expr, {"n": i}) for i in range(4)] == ["not one", "one", "not one", "not one"]
