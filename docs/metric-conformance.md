# Compare metrics with Tantivy

Run [the optional test](../tests/metric_conformance.py) with a trusted
Tantivy 0.26.2 Python binding. Set `TANTIVY_PATH` to its `site-packages`
directory as in the [query comparator](conformance.md).

```sh
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/metric_conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the worker imports Tantivy. It builds an in-memory index. The parent
runs `commit-typed` and `aggregate-tree` on a temporary Tallyho index.
Success prints a JSON summary of 84 checks. A mismatch stops the test
with a nonzero exit status.

Each document carries the same numbers and raw strings in ordinary
fields (`n`, `tag`) and JSON arrays (`j.n`, `j.tag`). Document `c` has no
ordinary values and empty arrays throughout.

| Generation | Change | Live numbers | Live tags |
| --- | --- | --- | --- |
| 1 | Add a, b and c | a: −3, 2, 2; b: 2, 9 | a: x, y, x; b: y |
| 2 | Replace a | a: −4, 9; b: 2, 9 | a: z; b: y |
| 3 | Replace a and delete b | a: −4 | a: x |

## Checks

The test sets `tantivy_metrics: true` on each Tallyho metric. It compares
the requested outputs directly, including explicit nulls. See
[metric options](metric-missing.md#match-tantivy-0262) for the defaults and scope.

- Each numeric field runs `extended_stats` with default sigma (2), zero,
  0.5 and a separate default-sigma request with `missing: 7`. The test
  checks all six deviation bounds, including population and sample bounds.
  With one observation both engines return null for every variance and
  deviation, and for the entire bounds object.
- Both field types run `value_count` and `cardinality` with and without a
  [missing substitute](metric-missing.md). Repeated values count separately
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
