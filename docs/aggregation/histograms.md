# Histograms and numeric buckets

Use a histogram level in a [chain](overview.md), [named tree](trees.md)
or [multi_collect](multi-collect.md) to group documents and run children
per bin. Choose [integer or fixed date intervals](#integer-and-fixed-date-intervals),
[UTC calendar intervals](#utc-calendar-intervals) or [F64 intervals](#nested-f64-histograms).
For typed keys without children, use [numeric_buckets](#standalone-numeric-buckets).

## Counts and bounds

Each key starts a half-open interval. Bounds select the **whole bins
containing both endpoints**. The first key can fall below the minimum,
and a bin starting exactly at the maximum is included. Supply both
endpoints with `min <= max`. The same rules apply to standalone F64 bins.

- By default, each document contributes once per bin per parent, even
  with repeated values. Missing values contribute nothing. A child metric
  reads all values of the document, including values outside the bin.
  See [aggregations](overview.md) for a repeated-price example.
- `min_doc_count` defaults to 1, producing sparse output. A positive
  minimum filters merged counts. Set it to `.Some(0)` (JSON `0`) to
  fill gaps between occupied bins per parent.
- Only with a zero minimum can `extended_bounds` widen that span or
  supply it when no bins are occupied. `hard_bounds` clips collection
  and the combined span. Hard bounds alone never create bins.

Histogram levels sort by ascending bin. Leave `order` and `size` unset.
Omitting bounds and offsets preserves the original JSON shape.

## Integer and fixed date intervals

```blood
let level = Level {
    kind: "histogram", field: "price", interval: 10,
    offset: .Some(-3), min_doc_count: .Some(0),
    hard_bounds: .Some(HistogramBounds { min: -10, max: 8 }),
    extended_bounds: .Some(HistogramBounds { min: -20, max: 20 }),
}
```

This returns keys `-13`, `-3`, `7` even with no matches.

The `offset` shifts the grid. The bin at `-13` includes values from `-13` through `-4`. For fixed
intervals the lower edge is `floor((value - offset) / interval) * interval + offset`.
Decimal keys can fall below `i64.MIN` or below zero for an offset unsigned
histogram.

Use signed `HistogramBounds` for signed integers and `date_histogram`
levels. Dates use Unix milliseconds throughout. For `U64`, use
`hard_bounds_u64` and `extended_bounds_u64` with `UnsignedHistogramBounds { min, max }`.
Use a registered schema, `typed_aggregation`, or explicit `numeric_type: "u64"`
for collection.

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

## Nested F64 histograms

Set `interval_f64` on a `histogram` level for an F64 fast field. For
example, group ratings by category and sum sales in each occupied bin:

```blood
let request = Aggregation { levels: [
    Level { kind: "terms", field: "category" },
    Level { kind: "histogram", field: "rating",
        interval_f64: .Some(0.5), offset_f64: .Some(0.125),
        min_doc_count: .Some(0),
        extended_bounds_f64: .Some(NumericBounds { min: 0.125, max: 4.625 }),
        hard_bounds_f64: .Some(NumericBounds { min: 0.125, max: 4.625 }) },
    Level { kind: "sum", field: "sales" },
] }
let rows = aggregate(index, query, request)?
```

The first bin covers `[0.125, 0.625)`. Both bounds select whole bins,
so the last bin includes 5.0.
Set `count_values: true` on the histogram to count every rating in the
bin, including duplicates. For example, two ratings of 0.5 then add two
to the first bin and the child adds the document's sales twice.

Use a finite positive width and a finite offset (default zero). Leave
`interval` at its default of 1 and omit integer bounds and offsets.
Registered schemas supply the field type. For raw columns containing
sortable F64 keys, specify `numeric_type: "f64"` explicitly.

Use `extended_bounds_f64` and `hard_bounds_f64` with `NumericBounds`
and finite endpoints. Paths contain the JSON number spelling of each
lower edge as a string. Ordering uses the integer bin number. Edges use
binary F64 arithmetic, `n * interval_f64 + offset_f64`, with positive
zero for either zero sign. Indistinguishable edges and bin numbers
reaching 2^53 in magnitude fail with `Limit`, as in the standalone
collector. Conflicting labels also fail.

## Reduction and limits

`aggregate_shard` and `aggregate_tree_shard` keep occupied bins and their
descendants. Both APIs defer gap filling and count filtering until reduction.
Keep the same grid (width and offset), hard bin range and `count_values`
setting across shards. You can change the minimum
and extensions when reducing. With zero shards the reducer can infer
unsigned bounds and emit empty bins. Empty bins have no metric samples;
a nested histogram with its own extension can still emit bins. In a
[named tree](trees.md), a zero-count `filter`, `filters` or
`missing` parent can therefore have a complete histogram. A parent dropped
by a count threshold or size cut incurs no gap filling for its children.

All collected groups count toward `max_buckets`, including those later
filtered out. Each generated bin costs one additional group, one work
unit, its key bytes and its full output path. [multi_collect](multi-collect.md) shares
these budgets across siblings. [filter_buckets](selections.md#filter-buckets) also enforces each
filter's nested bucket limit. Oversized spans fail with `Limit` before
iteration; malformed controls fail with `Invalid`.

## Standalone numeric buckets

`numeric_buckets(index, query, request)` returns `Vec<NumericBucket>` in
ascending key order. Each bucket has a `TypedValue` key and a `u64`
count. `NumericBuckets` and `NumericBucket` support `std.json`.

```blood
let terms = numeric_buckets(index, query, NumericBuckets { field: "units" })?
let bins = numeric_buckets(index, query, NumericBuckets {
    field: "rating", interval: .Some(0.5), offset: 0.125
})?
```

The CLI accepts the request under `buckets` and an optional `query`.
This example counts every value of a fast `F64` field:

```sh
echo '{"buckets":{"field":"rating","interval":0.5,"offset":0.125,"count_values":true}}' | th numeric-buckets ./index
```

Omit `interval` for exact terms. On a registered schema, use an `I64`,
`U64`, `F64`, `Bool` or `Date` field with fast access, even if
`indexed: false`. Integer keys retain all 64 bits. Dates use UTC
milliseconds. Signed zeros share a key. Schemaless indexes
read raw signed numbers; an absent column yields an empty result.

For an `F64` histogram, supply a positive finite interval and a finite offset
(default zero). The key is the inclusive lower edge, `offset + n * interval`.
The next edge is exclusive. In the example, `-0.375` and `0.0` both belong
to `[-0.375, 0.125)`. Edges use binary floating-point arithmetic. The collector
checks the estimated bin and its immediate neighbor. It fails with `Limit`
if the absolute floored quotient or corrected bin number reaches 2^53,
if adjacent edges coincide, or if it cannot establish finite edges
containing the value. Each edge is computed from its integer bin number.
A nonzero offset requires an interval.

### Counting values

The collector uses `visit_fast` and reads no stored documents. Query nodes
and filters select live matches. Hit pagination does not affect counts.
Missing values contribute nothing. By default a document contributes once
to each bucket it reaches, even with repeated or nonadjacent values.
Set `count_values: true` to count every occurrence in an `F64` histogram.
With interval 1 and offset 0, `[0.1, 0.2, 0.1]` contributes 3 to the bin
at 0, compared with 1 by default.

`min_doc_count` is a `u64` threshold on the resulting count, including
when counting occurrences. See [counts and bounds](#counts-and-bounds)
for the default threshold and gap filling.
For exact terms, zero and one both return all observed keys. Exact terms
reject `count_values: true` and either bounds option with `Invalid`,
even on an empty index.

Use `hard_bounds` and `extended_bounds` with `NumericBounds { min: f64, max: f64 }`.
Both endpoints must be finite. Signed zeros compare equal and the
collector emits positive zero.

```blood
let bins = numeric_buckets(index, query, NumericBuckets {
    field: "rating", interval: .Some(0.5), min_doc_count: 0,
    hard_bounds: .Some(NumericBounds { min: 0.0, max: 1.25 }),
    extended_bounds: .Some(NumericBounds { min: -0.5, max: 0.5 })
})?
```

For ratings `1.4` and `1.5`, this returns keys `0`, `0.5`, `1` with
counts `0`, `0`, `1`. The upper hard bound selects the bin `[1, 1.5)`.

### Limits

`max_buckets` limits distinct keys before threshold filtering and includes
generated bins (default and maximum 100,000). `max_work` charges one unit
per matching document, including missing fields, one per value delivered
by the visitor, including values outside hard bounds, and one per generated
empty bin (default and maximum 16,777,216). The collector checks the clipped
span against both budgets before allocating or walking the filled result.

Zero caps, malformed bounds and unsupported combinations fail with `Invalid`.
Exceeding a cap, requesting a cap above its maximum or encountering an
unrepresentable bin fails with `Limit` without partial results. The collector
validates bound endpoints even on empty indexes.
