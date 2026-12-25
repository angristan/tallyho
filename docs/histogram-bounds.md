# Fixed histogram bounds

Set these fields on an integer `histogram` or a fixed `date_histogram`
level. Omitting them keeps the original sparse output and JSON shape.
The effective minimum document count for a fixed histogram is 1.

```blood
let level = Level {
    kind: "histogram", field: "price", interval: 10,
    offset: .Some(-3), min_doc_count: .Some(0),
    hard_bounds: .Some(HistogramBounds { min: -10, max: 8 }),
    extended_bounds: .Some(HistogramBounds { min: -20, max: 20 }),
}
```

This returns keys `-13`, `-3`, `7` even with no matches. Each key starts
a half-open interval. For example, `-13` includes values from `-13` through
`-4`. Bounds select the **bins containing both endpoints**, so the first
key can be below the minimum.

- `offset` shifts the grid. The lower edge is
  `floor((value - offset) / interval) * interval + offset`. Dates use
  Unix milliseconds throughout. Decimal keys can fall below `i64.MIN`
  or below zero for an offset unsigned histogram.
- `hard_bounds` discards bins outside the selected range during collection.
  It never creates bins on its own.
- `min_doc_count: .Some(0)` (JSON `"min_doc_count": 0`) fills gaps
  between occupied bins per parent.
  `extended_bounds` adds both endpoints to that span before clipping to
  hard bounds. It also supplies a span when there are no occupied bins.
  A positive minimum filters merged document counts and rejects extensions.
  A document contributes once per bin, including when values repeat.
- For `U64`, use `hard_bounds_u64` and `extended_bounds_u64` with
  `UnsignedHistogramBounds { min, max }`. Use a registered schema,
  `typed_aggregation`, or explicit `numeric_type: "u64"` for collection.
  Signed bounds apply to signed integers and dates. Both endpoints are
  required and `min <= max`. Calendar intervals reject these controls.
  For fractional bins see [numeric buckets](numeric-buckets.md).

`aggregate_shard` keeps occupied bins and their descendants. Reduction
requires the same grid and hard bin range. You can change the minimum
and extensions when reducing. With zero shards the reducer can infer
unsigned bounds and emit empty bins. Empty bins have no metric samples;
a nested histogram with its own extension can still emit bins.

All collected groups count toward `max_buckets`, including those later
filtered out. Each generated bin costs one additional group, one work
unit, its key bytes and its full output path. `multi_collect` shares
these budgets across siblings. `filter_buckets` also enforces each
filter's nested bucket limit. Oversized spans fail with `Limit` before
iteration; malformed controls fail with `Invalid`.
