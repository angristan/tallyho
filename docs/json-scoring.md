# Rank JSON strings with BM25

Use `@scored_term` or `@scored_phrase` on an [indexed JSON field](typed-json-design.md).
They match the same documents as `@term` and `@text`, respectively.
The latter two give every matching document the clause boost once.

```sh
th query-typed INDEX 'meta:["x"]@scored_term:"red"'
th query-typed INDEX 'meta:["x"]@scored_phrase:"red red"~1'
```

In Blood, call `typed_json_scored_term(schema, "meta", ["x"], "red")`
or `typed_json_scored_phrase(schema, "meta", ["x"], "red red")`.
Set `slop` to 1 on the returned clause for the second example. The corresponding
`JsonPredicate` variants are `ScoredTerm` and `ScoredPhrase`.

## Frequency

The field analyzer or snapshot default must emit exactly one token for
a term and 1–1,024 tokens for a phrase. A one-token phrase scores like a
term. Both count every matching token at the path across array elements,
duplicate keys and repeated roots in the document.

For longer phrases, the default `tf` sums the counts from individual strings at the
path. By default each string contributes its [ordered starts](phrases.md).
Starts can overlap. Several endings for one start count once.
For example, with ordinary word tokenization,
`{"x":["red red red","red"]}` gives `red` a frequency of four and
`red red` a frequency of two, even with slop 1.

With [`tantivy_json_positions`](json-lexical.md#positions-across-strings),
the matcher counts starts across the path. For example, `["red","red","red"]`
gives `red red` two starts at offsets `[0,2]` and none at `[0,1]` with zero slop.

Slop defaults to zero. Use `~1` through `~1024` to allow extra positions
across an ordered phrase. Set [Clause.positions](phrases.md#query-positions)
to override analyzer gaps. With positive slop, `tantivy_slop: true`
counts [merged position pairs](slop.md) and limits slop to 255 for
three or more analyzed words. For example, `red red` with
slop 1 can then match a single `red`. See [limits](typed-json-design.md#limits)
for operand sizes and [query work](json-lexical.md#query-work) for scan costs.

## Statistics

Use the [BM25 formula](scoring.md) with **document length fixed at 1**.
`tantivy_norms` therefore has no effect on JSON scores. Multiply the
result by the clause boost.

- **Document frequency** counts each document containing the word at
  the requested path once, even if other phrase words are absent. Sum
  the word IDFs in phrase order, including repeats. `explain` preserves
  the analyzed sequence.
- **Average length** divides the field total across all paths by `N`.
  Each emitted string token, number and Boolean contributes one. An
  integer stored in two domains still counts once. Nulls and containers
  add nothing.
- By default, `N` counts live documents with the field, including an
  empty object. Only live rows contribute to the total and frequencies.
  Filters leave the statistics unchanged.

During ranking, Tallyho shares document frequencies across clauses for
each field, path and word. It computes the BM25 weight once per scored
clause with nonzero boost and reuses it across segments. Two phrases
with the same distinct words can have different weights because each
repetition contributes its own IDF.

Set `Query.tantivy_stats = true` to use all physical rows in segments
with at least one live row. Missing fields add one to `N` with zero length.
Deleted and superseded rows contribute to statistics but cannot appear
as hits. Compaction can change scores when you reload the snapshot.

The [Tantivy comparison](json-score-conformance.md) covers terms and
both adjacent and gapped exact phrases. The [local scoring tests](../tallyho/json_scoring_tests.blood)
also check ordered slop, boosts, explanations and projection fallback.
See the [position tests](../tallyho/json_positions_tests.blood) for
explicit offsets and opt-in slop.
