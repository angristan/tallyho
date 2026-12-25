# Histogram bounds

Use these fields with integer `histogram` levels and with both fixed and
UTC calendar `date_histogram` levels. Omitting them keeps the sparse output
and JSON shape: only bins with at least one document appear.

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

- `offset` shifts the grid. For fixed intervals the lower edge is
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
  required and `min <= max`.
  For F64 fields use [fractional histograms](fractional-histogram.md):
  set `interval_f64` and use `offset_f64`, `hard_bounds_f64` and
  `extended_bounds_f64` with `NumericBounds` for the endpoints. For
  occurrence counts see standalone [numeric buckets](numeric-buckets.md).

All histogram levels count documents and sort by ascending bin. Leave
`order` and `size` unset. A child metric reads all values of each document
in the bin, including values outside it. See [aggregations](analytics.md)
for a repeated-price example.

## UTC calendar intervals

Leave `interval` at 1. Set `calendar` to `"second"`, `"minute"`, `"hour"`,
`"day"`, `"week"`, `"month"`, `"quarter"` or `"year"`. Weeks start on Monday
and quarters start in January, April, July and October. A signed offset
shifts each UTC boundary by that many milliseconds. For example:

```blood
let level = Level {
    kind: "date_histogram", field: "when", calendar: "month",
    offset: .Some(3_600_000), min_doc_count: .Some(0),
    extended_bounds: .Some(HistogramBounds { min: 0, max: 3_600_000 }),
}
```

January 1970 starts at 01:00 UTC on this grid. Midnight still belongs
to December, so even an empty result includes December 1 at 01:00
(`-2674800000`) and January 1 at 01:00 (`3600000`). Gap filling follows
Gregorian month lengths, including leap days.

## Reduction and limits

`aggregate_shard` and `aggregate_tree_shard` keep occupied bins and their
descendants. Both APIs defer gap filling and count filtering until reduction.
Keep the same grid and hard bin range. You can change the minimum
and extensions when reducing. With zero shards the reducer can infer
unsigned bounds and emit empty bins. Empty bins have no metric samples;
a nested histogram with its own extension can still emit bins. In a
[named tree](aggregation-tree.md), a zero-count `filter`, `filters` or
`missing` parent can therefore have a complete histogram. A parent dropped
by a count threshold or size cut incurs no gap filling for its children.

All collected groups count toward `max_buckets`, including those later
filtered out. Each generated bin costs one additional group, one work
unit, its key bytes and its full output path. [multi_collect](multi-collect.md) shares
these budgets across siblings. [filter_buckets](filter-buckets.md) also enforces each
filter's nested bucket limit. Oversized spans fail with `Limit` before
iteration; malformed controls fail with `Invalid`.
