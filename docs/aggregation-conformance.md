# Compare aggregation trees with Tantivy

Run [the optional test](../tests/aggregation_conformance.py) with a release
build of `th` and the trusted Tantivy 0.26.2 Python binding. Set
`TANTIVY_PATH` to its `site-packages` directory, as in the
[query comparator](conformance.md).

```sh
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/aggregation_conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the worker imports Tantivy. It builds an in-memory index. The parent
runs `commit-typed` and `aggregate-tree` on a temporary Tallyho index,
prints a JSON report and exits nonzero on disagreement. It runs 30
comparisons: 26 bucket and metric checks plus four hit projections.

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

## Repeated numeric values

[Tallyho counts each document once per bucket by default](../tallyho/multi_aggregate_tests.blood).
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

## Top hit projections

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
occurrence of each reference keyword to match [Tallyho fast fields](fast-fields.md).
Both engines returned empty arrays for missing values and preserved
`b`'s repeated numbers `[2, 2]` in generation four.

For duplicate-preserving comparisons, see [hit pages](hit-pages-conformance.md)
and [pages with sibling metrics](aggregation-options-conformance.md).
The [metric comparison](metric-conformance.md) covers missing values,
cardinality and extended statistics on both ordinary and JSON fields.

## What the binding supports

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
must match; other buckets are matched by path. Hit IDs come from
Tantivy's `docvalue_fields`; its encoded sort values are excluded.
