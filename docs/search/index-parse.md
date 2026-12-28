# Parsing with the index analyzer

Use `parse_index` on the [typed snapshot](../fields/typed-index.md) you will search.
It accepts the same syntax and [options](syntax.md) as
[`parse_typed`](typed-parse.md) and returns an ordinary `Query`.

The CLI can parse and search the same pinned snapshot in one call:

```sh
th query-index "$idx" '+body:the body:red'
echo '{"text":"the AND red","options":{"default_fields":["body"]}}' | th parse-index "$idx"
echo '{"text":"body:the bad:x body:red"}' | th parse-index-lenient "$idx"
```

`parse-index` returns a `Query` for inspection or reuse. The lenient
command also returns warnings. Separate CLI calls can see different
generations if another process commits between them.

```blood
let options = tallyho.ParseOptions {
    default_fields: ["title", "body"],
    field_boosts: [tallyho.FieldBoost { field: "title", boost: 2.0 }]
}
let query = tallyho.parse_index(index, "+the \"red the fox\"", options)?
let page = tallyho.search(index, query)?
```

Suppose `body` drops `the` and `title` keeps it. Only `title` can satisfy
`+the`, with its configured boost. The optional phrase can score in either
field. In `body`, `red` and `fox` must be two positions apart: `red swift fox`
matches and `red fox` does not. In `title`, all three words must match.

## What changes during parsing

- An ordinary term or phrase that produces zero tokens disappears from
  its Boolean group. `body:the AND body:red` becomes a search for `red`.
  `+body:the (body:red OR body:blue)` still requires `red` or `blue`.
  A raw tokenizer can emit one token with an empty spelling; that token
  survives.
- Blank input matches all live documents. Nonblank input that loses every
  operand matches none. An empty exclusion disappears too. A query that
  starts with only exclusions, such as `-body:red`, keeps its usual meaning
  when the exclusion survives.
- When a term produces several tokens, the query keeps the original text
  as a phrase. The planner recovers positions during search, including
  gaps and overlapping [n-grams](../analysis/tokenizer.md). A phrase stays within one
  field. [Repeated values](../fields/text-options.md#repeated-text-fields) keep their usual position gaps;
  snippets mark matches within a single value.
- With no `default_fields`, an unqualified term remains one clause. A field
  can match a single token while another matches a phrase. `explain`
  reports these alternatives in `field_words` when the planner expands
  per-field analyzers. As in `parse_typed`, list fields in `default_fields`
  to apply named boosts or fuzzy settings to unqualified input.

`fuzzy_fields` applies to plain terms after analysis. A stopword disappears
and a term producing several tokens becomes a phrase. An explicit `the~`
on a field that drops `the` fails validation. Explicit prefix, fuzzy,
regex, set, range, JSON and other typed operators keep their
existing validation and scoring rules. A stopword used as a text range
endpoint, for example, still fails validation.

With `tantivy_phrase_prefix: true`, a quoted text prefix needs two tokens
after filtering. If `body` drops `the`, `body:"the re"*` fails strict
parsing. Lenient parsing drops it and warns once per failed field. When
any field can run the prefix, both parsers keep only usable alternatives
without warnings. With field-specific analyzers, an unqualified quoted
prefix expands into named leaves before pruning (256 leaves per query).

## Fields without positions

A [basic or frequency-only field](../fields/text-options.md) can handle a one-token
phrase or phrase prefix. If analysis yields several tokens (even for
`red-fox`), the parser skips that field when another alternative works.
This applies both with and without explicit `default_fields`.

When missing positions leave no usable alternative, including for a
named field, `parse_index` returns `Error.Invalid`. `parse_index_lenient`
prunes the operand and adds one `positions unavailable for FIELD` warning
per affected field at the operand's original UTF-8 byte offset. More than
32 warnings gives `Error.Limit`. Direct queries get no parser recovery.

## Negation and optional terms

The examples below use `body` as the only default field. The parser prunes
each group before applying its surrounding `NOT`:

| Input | Result after dropping `the` |
| --- | --- |
| `NOT (fox AND NOT the)` | `NOT fox` |
| `the AND NOT fox` or `the -fox` | No matches |
| `blue OR (the AND NOT fox)` | `blue` |
| `blue OR (NOT fox OR the)` | `blue OR NOT fox` |
| `+(NOT fox) -the blue` | Require `NOT fox`; `blue` adds score |
| `+(NOT fox) +the blue` | Require `NOT fox`; `blue` adds score |
| `+the -fox blue` | Require both `blue` and `NOT fox` |

An explicit complement can match on its own. A conjunction that loses
its only positive condition can still exclude documents from an enclosing
conjunction, but cannot introduce a new complement into an `OR` or `NOT`.
A surviving `+` group keeps other alternatives optional, even if it
requires a complement. If every required group disappears, at least one
remaining alternative must match. A surviving `-` exclusion by itself
cannot replace a lost requirement.

Tantivy 0.26.2 rejected `the AND NOT fox` after filtering and returned no
hits for `+(NOT fox) +the blue` in a direct comparison. Use a positive
requirement when sharing queries between engines.

## Validation and cost

`parse_index` requires a schema. A schemaless index, malformed syntax or
a field without the requested access returns `.Invalid`. With
[`extended_operators: true`](parse-operators.md), `FAST_RANGE` and
`FAST_EXISTS` can use fast-only fields. See the
[CLI example](../cli.md#import-objects-and-search-fast-only-fields) for
passing options through `parse-index`. Limits apply before removing
empty operands. `parse_index_lenient` returns a `LenientQuery` with the
same syntax recovery and UTF-8 byte offsets as `parse_typed_lenient`.
Removing stopwords adds no warnings. Invalid configuration, planning
errors and resource limits still fail.

Parsing analyzes each operand once per field in a temporary plan without
scanning documents. Discarded and surviving operands share the limits of
8,192 field variants, 16 MiB of expanded input and 16 MiB of planned output.
Search plans the returned query again. Reparse if you switch to
an index with different analyzers: the query retains source text for
surviving operands, and discarded operands cannot be recovered from it.
