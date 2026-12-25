# BM25 for exact typed terms

Use `typed_scored_term` when the rarity of an exact value should influence ranking.
For example, to add the score for edition 7 to the score for `fox`:

```blood
let query = Query { clauses: [
    Clause { field: "title", text: "fox" },
    typed_scored_term(schema, "edition", .I64(7))?,
] }
let page = search(index, query)?
```

Both leaves are optional. A row matching both receives their sum. Set the
edition clause's `occur` to `"must"` to require it. `typed_clause` still
gives scalar matches a constant score of 1, and `typed_filter` still
requires a match with a score of 0. Clause boosts apply as usual.

## Parsing and JSON

`ParseOptions { score_exact: true }` enables the same behavior for literals
in `parse_typed`, `parse_index` and their lenient versions. The default is
`false`. For example, pass this JSON to `th parse-index ROOT`:

```json
{"text":"title:fox OR edition:7 OR label:\"New York\"","options":{"score_exact":true}}
```

The returned query can go directly to `th search ROOT`. The two scalar
clauses use these forms (defaults omitted):

```json
[
  {"kind":"scored_number","field":"edition","numbers":[7]},
  {"kind":"scored_tag","field":"label","text":"New York"}
]
```

`scored_number` takes one encoded signed key for I64, U64, F64, Bool or
Date. `scored_tag` takes the exact key for Keyword, Ip or Bytes. Use the
builder or parser to encode unsigned and floating-point values, dates,
addresses and bytes. Matching follows Tallyho's existing typed keys, including
millisecond dates and a single key for both floating-point zeros. Both forms
require an indexed field of the appropriate kind in a typed snapshot.

`edition:[7 TO 7]` remains a range with a constant score. The parser also
leaves comparisons, sets, existence tests, keyword expansions, facets, JSON
and text unchanged. The builder rejects unsupported kinds.

## Statistics and limits

Each matching document contributes once to document frequency and uses
term frequency 1. Average field length counts **all values**, including
duplicates. Keyword uses the number of values in the row as its length,
as in Tantivy raw text with the `basic` index option. All other supported
types use row length 1. For example, `[7, 7]` and `[7]` score equally
for integer 7 in the same snapshot. `["x", "x"]` scores below `["x"]`
for Keyword `x`.

- By default the population includes live rows containing the field.
- `query.tantivy_stats = true` includes every row of each segment with
  at least one live row. Missing fields add to the population with zero
  values. Replaced and deleted rows still contribute values and document
  frequencies until their segment disappears or is compacted. Only live
  rows can match.
- `query.tantivy_norms = true` applies Tantivy's field length quantization
  to Keyword. Set both flags for the comparison below. Parsing leaves
  these flags at their defaults.
- `search_combined` and `aggregate_tree_combined` pool the counts before
  computing weights. `explain` reports the encoded clause and its boosted
  contribution independently of pagination.

Each ranked exact clause scans row metadata for statistics and again for
matches. Membership-only requests skip the statistics pass. There is no
index format change. Exact scans share the 10,000,000-unit query budget
with JSON operations. Each pass charges rows and all entries in the row's
numeric or tag list (one unit plus one per 16 bytes of query field name).
Tag comparisons also charge the bytes compared for equal-sized values
until the first match. Statistics charge one extra unit per segment and
clause. Combined ranking reserves 256 bytes per active exact clause from
its accounting budget. Repeated clauses spend work separately. Exceeding
a budget returns `Limit`; the usual 256-clause and 65,536-byte key limits
also apply.

## Reproduce the comparison

```sh
blood test tallyho/exact_score_tests.blood --engine native --release
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/exact_score_conformance.py ./th --binding "$TANTIVY_PATH"
```

`TANTIVY_PATH` names a trusted directory containing the optional Tantivy
0.26.2 Python binding. The script uses synthetic data and temporary indexes.
It compares 16 queries across initial indexing, replacement, deletion and
compaction. It checks IDs, counts, scores, ranking up to ties and Tallyho
explanations. The comparison allows relative error `2e-5` or absolute
error `1e-6` for Tantivy's single-precision scores. Dates in the comparison
are aligned to whole seconds. Tantivy's higher-frequency text recording
options for raw fields are outside this comparison.
