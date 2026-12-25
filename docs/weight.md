# Weight scores by a numeric field

Set `Query.weight_by_field` to the name of a fast `I64`, `U64` or `F64` field.
For example, to rank matches for “red” using a popularity signal:

```json
{
  "clauses": [{"field": "body", "text": "red"}],
  "weight_by_field": "votes",
  "limit": 10
}
```

The field can be fast-only. Tallyho checks the typed schema even on empty
indexes, count requests and zero-size pages. An undeclared, non-fast or
unsupported field (including `Date` and `Bool`) or a schemaless index yields
`Invalid`. Names longer than 1024 bytes yield `Limit`.

Tallyho uses the first value in document order. For `[6, 14]`, the multiplier
is 3. Missing, zero and negative first values leave the score unchanged.
The field changes ranking only: a match with a base score of zero still
scores zero. Use an explicit `{"kind":"all"}` clause for a unit base score.

```
weight_factor = log2(2 + max(first_value, 0))
score = (base * decay_factor) * weight_factor
```

`explain` reports `weight_factor` alongside the existing base and decay
factor. Clause and node contributions stay unweighted. Omitting the option
preserves the original query and explanation JSON. A nonfinite final score
fails a ranked request with `Invalid`. Membership-only requests skip scoring.

## Execution

The planner resolves the field type once. Ranking reads one packed column
value, decodes its numeric key and applies the factor before heap admission
or cursor comparison. A field sort retains its usual precedence. Custom
scoring callbacks receive the weighted score. Grouped hits and `multi_collect`
share the same score calculation; a ranked tree can still collect winners
when the page limit is zero. Ranked shard reduction checks both the query
and the selected numeric type.

Weighted queries skip competitive block pruning because the lexical upper
bounds omit the multiplier. An ordered term union must also inspect later
matches, since equal base scores can have different weights.

## Checking compatibility

```sh
blood test tallyho/weight_tests.blood --engine native --release
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/weight_conformance.py ./th --binding "$TANTIVY_PATH"
```

The optional comparison calls `Searcher.search(weight_by_field=...)` in a
separate Python process using the supplied tantivy-py 0.26.2 site-packages
directory. It compares all-query and BM25 scores by ID and rank with a
relative tolerance of `3e-6`, allowing different tie orders. Tallyho uses
f64 throughout. The binding can round close scores together or return
infinity for large finite weights such as `1e100`; Tallyho can represent
that multiplier and checks the final product for overflow. Python has no
role in native scoring.
