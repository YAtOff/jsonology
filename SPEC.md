# jsonology — Specification (v1)

Status: confirmed by owner after design review (3 grilling rounds, 2026).

## Purpose

A from-scratch, zero-dependency Python library that evaluates a JSON DSL
against a context object. Expressions are authored by trusted teammates and
stored in rules/config; the library errors loudly and applies no artificial
input limits.

Package name `jsonology` (verified free on PyPI). Originally `jsonlogi`,
renamed before first release: the old name was one typo away from
`jsonlogic` / `jsonlogic-py`, which are different tools.

## Grammar

An **expression** is one of:

- a JSON scalar (number, string, `true`, `false`, `null`) — a literal
- a string starting with `$.` — a path into the context
- an operator object: `{op: [args...]}` where every arg is itself an expression
- any of the above nested recursively

Rules:

- Operator objects have **exactly one key**; otherwise `ExpressionSyntaxError`.
- Bare lists are not expressions → `ExpressionSyntaxError`.
- Consequently there are **no array or object literals**: a bare list operand
  is a syntax error, and a single-key dict in operand position is always an
  operator object (`{"x": 1}` there fails as an unknown operator). Values of
  any shape enter expressions only through paths.
- Unknown operator → `ExpressionSyntaxError` naming the operator.
- **Strict arity**: comparisons and regex match (`=~`, `!~`) exactly 2 args ·
  `if` exactly 3 · `and`/`or` ≥ 1 · `not` exactly 1.
- No escape hatch for literal strings that start with `$.` (documented
  limitation). Context keys containing dots are unsupported (documented
  limitation).
- No custom-operator registration in v1.

## Paths

- `$.user.address.city` — dot-nested object access.
- `$.items.0` — numeric segments index lists.
- Missing path evaluates to `null`, so `{"==": ["$.nickname", null]}` is the
  "is unset" idiom.
- Bare `$` evaluates to the entire context; the context may itself be a list
  (`evaluate("$.0", ["a", "b"])` → `"a"`).

## Operators (12)

`==` `!=` `>` `<` `>=` `<=` `=~` `!~` `if` `and` `or` `not`

### Comparisons — strict, no coercion

- `"5" == 5` → `false` (and `!=` → `true`); cross-type equality is always
  `false`/`true`, never raises.
- `5 == 5.0` → `true` (int/float unify).
- `null == null` → `true`.
- `true == 1` → `false`: `bool` is a **distinct type** from numbers.
- Ordering (`>` `<` `>=` `<=`):
  - numbers with numbers, strings with strings (lexicographic) — defined.
  - any cross-type pair, or any operand `null`, or two booleans →
    `EvaluationError`.
- `!=` is exactly the negation of `==` in every case.

### Regex match (`=~` / `!~`) — `[subject, pattern]`

- Exact 2-arity. Uses Python `re.search` (substring match; inline flags such as
  `(?i)` are supported).
- Returns strict `true`/`false` (unlike Ruby's `=~`, which returns a match
  index or `nil` — `0` is falsy in jsonology).
- `!~` is the exact negation of `=~` for valid inputs.
- Both operands must be strings; any non-string (including `null` / missing
  path) or an invalid regex pattern raises `EvaluationError`.

### `if` — `[condition, if_true, if_false]`

Lazy: only the taken branch is evaluated. Strict 3-arity. Corollary: dead
branches (and short-circuited `and`/`or` operands) are never validated, so
syntax errors inside them stay silent.

### `and` / `or` / `not`

- `and`/`or`: n-ary (≥ 1), **short-circuit** (evaluation stops at the first
  decisive operand), return strict `true`/`false`.
- `not`: unary, returns strict `true`/`false`.

### Truthiness (Python-style)

Applies to `if` conditions and `and`/`or`/`not` operands:

| value            | truthy? |
| ---------------- | ------- |
| `false`, `null`  | no      |
| `0`              | no      |
| `""`             | no      |
| `[]`, `{}`       | no      |
| everything else  | yes     |

## Errors

Exactly two exception types:

- `ExpressionSyntaxError` — malformed DSL (structure, arity, unknown operator,
  unparseable JSON string input, nesting too deep).
- `EvaluationError` — type trouble or invalid runtime arguments during
  evaluation (undefined ordering, non-string regex operands, invalid regex
  pattern).

Error messages carry the offending operator, a snippet of its arguments, and
the path of the failing subexpression within the expression tree
(e.g. `$.if[0].==[1]`). Python `RecursionError` is wrapped as
`ExpressionSyntaxError("expression too deeply nested")`.

## API

```python
evaluate(expression, data: Mapping) -> Any
```

- Accepts an already-parsed Python object **or** a raw JSON string; string
  parse failures raise `ExpressionSyntaxError`.
- Pure, stateless, thread-safe; never mutates `expression` or `data`.
- Returns any JSON value.

Non-JSON Python types in `data` (datetime, Decimal, …) are out of contract.
README recommends ISO-8601 strings for time comparisons (lexicographic `<`
works); NaN and other non-JSON floats are likewise out of contract.

## Build

- Direct interpretation — walk the JSON each call; no compile step. Add
  `compile()` only if profiling demands.
- MIT · Python ≥ 3.10 · `src/jsonology/` layout · `py.typed` · hatchling ·
  zero runtime dependencies · publish to PyPI once tests + README exist.

## Tests & docs

- pytest, table-driven golden tests (~90 cases): every operator × every edge
  (missing paths, cross-type, nesting, laziness, short-circuit) plus
  error-message assertions.
- Property-based tests (Hypothesis): totality of the two-exception contract
  over fuzzed expressions; equality and ordering algebraic laws; truthiness
  against a reference table; differential path resolution; laziness; purity
  and determinism; JSON-text vs object input agreement.
- Docs: a thorough README only (operator table, truthiness table, missing-path
  rules, the `$.` literal caveat). No doc site until a second consumer exists.

## Decision log (rejections worth remembering)

- **Reuse**: rejected — JsonLogic's Python ecosystem is alpha-grade and the
  syntax differs (`$.x` vs `{"var": "x"}`).
- **No coercion anywhere**: `"5" != 5`; strict typing chosen over JS-style
  coercion.
- **No variadic `if`**: else-chains expressed by nesting; strict arity
  throughout.
- **`and`/`or` return strict booleans**, not the decisive operand — the
  default-value idiom gets a dedicated `coalesce` operator someday, if wanted.
- **Python-style truthiness** (`[]`/`{}` falsy), not JS-style.
- **`bool` distinct from `int`**: guards against `$.count` matching `true`.
- **No operator extensibility, no depth limits, no input size limits** in v1
  (trusted-input model).
