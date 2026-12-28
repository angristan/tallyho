# Compare aggregation trees with Tantivy

Follow the [shared setup](conformance.md). Each driver prints JSON and
exits nonzero on disagreement. The [tree](../../tests/aggregation_conformance.py),
[metric](../../tests/metric_conformance.py) and [hit page](../../tests/hit_pages_conformance.py)
drivers use `commit-typed` and `aggregate-tree`. The
[combined driver](../../tests/aggregation_options_conformance.py) checks
pages and sibling metrics in the same tree.

```sh
python3 -ISB tests/aggregation_conformance.py ./th --binding "$TANTIVY_PATH"
```

## Bucket and projection checks

The tree driver runs 30 comparisons: 26 bucket and metric checks plus
four hit projections.

The test indexes six documents, replaces `a` and deletes `c`, then replaces
`a` again and deletes `b`. Each of these three generations runs eight
comparisons in addition to the projection:

- Tag and signed integer terms with missing keys and child statistics.
  Repeated tags count once. Each child sees all the document's numbers.
- The first two tags by sum of `rank`, ascending and descending, with the
  two highest-ranked IDs per tag. Powers of two give distinct sums and
  every document has a unique, single-valued rank.
- Five-unit histogram bins including gaps, and three half-open ranges
  under each tag.
- Tag/color tuples, then single, overlapping and missing-field filters.

### Repeated numeric values

[Tallyho counts each document once per bucket by default](../../tallyho/aggregation/multi_aggregate_tests.blood).
The first three generations put at most one value per document in each
range and bin. A fourth generation adds two comparisons with
`Level.count_values=true` on the range and histogram levels to match
Tantivy. Both indexes now contain only `a` (rank 1, numbers `[1, 2, 12]`)
and `b` (rank 2, numbers `[2, 2]`). Each document's tag equals its ID.

The range below 5 and the histogram bin `[0, 5)` each count four values.
Each match passes the entire document to the children, so statistics
include `12` twice. The test compares the count (10), sum (38), rank
sum (6), tag counts (`a: 2`, `b: 2`) and hits in descending rank order
(`b, b, a, a`). It also checks the children where only `12` matches.

### Top hit projections

The four projection comparisons use one numeric sort key, descending
`rank`, and no offset. They compare normalized projections and exclude
the encoded sort keys. Each generation requests up to six hits. Tantivy
returns a `docvalue_fields` map per hit. The test extracts the ID and
reads the other fields in request order (`tag`, `rank`, `n`, `color`).
It compares both the ordered IDs and the parallel `hit_fields` arrays,
including field names, types and value order. This checks that the
values stay paired with their IDs as `a` moves from last to first and back.

In generation one, Tantivy returned `["red", "blue", "red"]` for `a`'s
tags. Tallyho returned `["red", "blue"]`. The test keeps the first
occurrence of each reference keyword to match [Tallyho fast fields](../fields/fast-fields.md).
Both engines returned empty arrays for missing values and preserved
`b`'s repeated numbers `[2, 2]` in generation four.

For duplicate-preserving projections, see [hit pages](#compare-top_hits-pages-with-tantivy)
and [pages with sibling metrics](#check-paginated-hits-and-sibling-metrics-together).
The [metric comparison](#compare-metrics-with-tantivy) covers ordinary and JSON fields.

### What the binding supports

Tantivy 0.26.2 rejects `multi_terms`, `filters` and standalone `missing`
as unknown variants. It recognizes `filter`, but a query with
`"type":"term"` fails with “there are no variants”. The test uses nested
terms for tuple counts, separate term queries for filters, and live
documents minus an existence query for missing numbers. Terms accept
`missing` directly.

The comparator maps ranges by their bounds, converts integer keys to
decimal strings and compares tuple keys as JSON arrays encoded in a path.
It checks every path and rejects duplicates. It compares counts, sums,
minima, maxima, averages and ordered hit IDs exactly. Empty statistics
produce no Tallyho row. Histogram order and explicit child-metric order
must match; other buckets are matched by path.

## Compare metrics with Tantivy

```sh
python3 -ISB tests/metric_conformance.py ./th --binding "$TANTIVY_PATH"
```

The metric driver stops at the first mismatch. A successful run reports
84 checks.

Each document carries the same numbers and raw strings in ordinary
fields (`n`, `tag`) and JSON arrays (`j.n`, `j.tag`). Document `c` has no
ordinary values and empty arrays throughout.

| Generation | Change | Live numbers | Live tags |
| --- | --- | --- | --- |
| 1 | Add a, b and c | a: −3, 2, 2; b: 2, 9 | a: x, y, x; b: y |
| 2 | Replace a | a: −4, 9; b: 2, 9 | a: z; b: y |
| 3 | Replace a and delete b | a: −4 | a: x |

### Checks

The test sets `tantivy_metrics: true` on each Tallyho metric. It compares
the requested outputs directly, including explicit nulls. See
[metric options](../aggregation/metrics.md#match-tantivy-0262) for the defaults and scope.

- Each numeric field runs `extended_stats` with default sigma (2), zero,
  0.5 and a separate default-sigma request with `missing: 7`. The test
  checks all six deviation bounds, including population and sample bounds.
  With one observation both engines return null for every variance and
  deviation, and for the entire bounds object.
- Both field types run `value_count` and `cardinality` with and without a
  [missing substitute](../aggregation/metrics.md#supply-a-missing-value-to-a-metric). Repeated values count separately
  for `value_count`. Numeric substitutes include 7 and, for cardinality,
  2, which already occurs in the first two generations. Tallyho takes
  numeric literals as strings and calls numeric distinct counts
  `numeric_cardinality`. The test requires exact agreement on these small
  sets; it makes no accuracy claim for large cardinalities.
- For both string fields, `missing: "7"` leaves both counts unchanged.
  The test also checks `missing: "other"` for string cardinality. The
  native tests cover rejection of that literal for string `value_count`.

The test matches complete paths, rejects duplicates and maps Tantivy's
scalar `value` to Tallyho's `count`. JSON paths end in `j` on Tallyho.
Counts, extrema and integer sums must match exactly. Averages, sums of
squares, variances, deviations and bounds allow absolute and relative
tolerances of 1e-12 for floating-point rounding. Both outputs must be
finite, including fields outside the comparison.

## Compare top_hits pages with Tantivy

```sh
python3 -ISB tests/hit_pages_conformance.py ./th --binding "$TANTIVY_PATH"
```

A successful run reports 12 checks, zero failures and Tantivy segment
counts `[1, 2]`.

### What the test compares

Both engines start with four documents. The second commit replaces
`a`, deletes `c` and adds `e`. The middle page by ascending rank now
contains `e` and `d`, in that order, from different commits. The worker
requests each page directly across all live segments.

Each commit runs six root-level pages:

| Tantivy sort | from | size |
| --- | ---: | ---: |
| rank descending | 0 | 4 |
| rank ascending | 1 | 2 |
| rank descending | 3 | 2 |
| rank ascending | 1 | 0 |
| n ascending, rank descending | 0 | 4 |
| n descending, rank ascending | 1 | 2 |

The test checks the full live count, ordered IDs and every projected
field on each hit. It wraps Tantivy values in Tallyho's typed JSON
format in requested field order. With `docvalue_occurrences: true`,
`["z", "x", "z"]` and `[8, -2, 8]` must survive exactly, including order
and duplicates. Missing fields must return empty arrays.

### Where the APIs differ

These observations apply to the 0.26.2 binding and synthetic fixtures:

- `from` skips hits. In a separate four-hit probe, `offset: 1` alone
  left the page unchanged. With both `from: 2` and `offset: 1`, Tantivy
  skipped two. The comparison maps `from` to Tallyho's `hit_offset`.
- `from: 10, size: 2` on four hits triggered a Rust slice bounds panic
  in Tantivy. The routine test avoids that request. Tallyho returns
  an empty page beyond the last hit.
- Sorting repeated integers used the first value in both directions
  and put missing values first. The comparison sets `mode: "first"`
  and `missing_first: true` explicitly. Tallyho defaults to minimum
  ascending, maximum descending and missing last. Tantivy rejected
  `{"n":{"order":"asc","mode":"min"}}`.
- Sorting by the raw text field `id` or by `_score` returned null sort
  keys in the probe. A rank tie returned `c` before `b`, whereas Tallyho
  breaks ties by ascending ID. Every tested sort includes a unique rank.
  The comparison makes no claim about keyword order, scores or final ties.

See [Tallyho's page contract](../aggregation/top-hits.md#paging-hits-within-each-bucket) and
[the native tests](../../tallyho/aggregation/agg_hit_pages_tests.blood) for per-bucket
pages, explicit shard reduction, combined indexes and limits. This CLI
comparison checks the final page across commits; it does not inspect
Tallyho's intermediate shard state.

## Check paginated hits and sibling metrics together

```sh
python3 -ISB tests/aggregation_options_conformance.py ./th --binding "$TANTIVY_PATH"
```

Each generation runs one tree. The `red` and `blue` terms buckets share
documents `a` and `e`. Each bucket skips its first hit and returns two,
sorted by `group` ascending then `rank` descending. Sibling `extended_stats`
and `value_count` include every number in the bucket, substituting −10 once
per document without numbers. Generation two deletes `b`, moves `d` from
blue to red with new values and adds `f` to blue.

| Generation | Team | Documents | Page IDs | Value count | Sum |
| --- | --- | ---: | --- | ---: | ---: |
| 1 | red | 3 | e, a | 4 | −14 |
| 1 | blue | 4 | a, d | 6 | 1 |
| 2 | red | 3 | a, d | 4 | −14 |
| 2 | blue | 4 | a, f | 6 | 6 |

The test matches rows by path and checks ordered IDs and typed projections
exactly. With `docvalue_occurrences=true`, `a` retains tags `[a, x, a]`
and numbers `[3, 3]` in both buckets. Document `d` changes from `[0, 7]`
to `[]`. Counts, sums and extrema must match exactly. Other statistics,
including deviation bounds, use relative and absolute tolerances of `1e-12`.

The sort pairs are unique. Identical match-all scores therefore play no
role in the page comparison. As in the [page probes](#where-the-apis-differ),
Tantivy accepted `offset: 1` but returned the first page. It required
`sort` and rejected `count` as an unknown aggregation. The tree uses
`from` for `hit_offset` and compares `value_count` directly.
