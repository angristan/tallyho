# Numeric buckets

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
This example counts every value of an indexed `F64` field:

```sh
echo '{"buckets":{"field":"rating","interval":0.5,"offset":0.125,"count_values":true}}' | th numeric-buckets ./index
```

Omit `interval` for exact terms. A registered schema requires an indexed
`I64`, `U64`, `F64`, `Bool` or `Date` field. Integer keys retain all 64 bits.
Dates use UTC milliseconds. Signed zeros share a key. Schemaless indexes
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

## Counts and bounds

The collector uses `visit_fast` and reads no stored documents. Query nodes
and filters select live matches. Hit pagination does not affect counts.
Missing values contribute nothing. By default a document contributes once
to each bucket it reaches, even with repeated or nonadjacent values.
Set `count_values: true` to count every occurrence in an `F64` histogram.
With interval 1 and offset 0, `[0.1, 0.2, 0.1]` contributes 3 to the bin
at 0, compared with 1 by default.

`min_doc_count` is a `u64` threshold on the resulting count, including
when counting occurrences. The default is 1. Zero fills gaps between
the first and last occupied histogram bins. For exact terms, zero and
one both return all observed keys. Exact terms reject `count_values: true`
and either bounds option with `Invalid`, even on an empty index.

Both bounds options take `NumericBounds { min: f64, max: f64 }`.
Both endpoints must be finite and `min <= max`. Signed zeros compare
equal and the collector emits positive zero. Each endpoint selects the
whole bin containing it, including a bin starting exactly at `max`.

- `hard_bounds` discards values outside the selected bins and clips the
  output. Hard bounds alone never create bins.
- `extended_bounds` requires `min_doc_count: 0`. It widens the observed
  span to include the specified bins, even when no values matched.
  Hard bounds clip the combined span.

```blood
let bins = numeric_buckets(index, query, NumericBuckets {
    field: "rating", interval: .Some(0.5), min_doc_count: 0,
    hard_bounds: .Some(NumericBounds { min: 0.0, max: 1.25 }),
    extended_bounds: .Some(NumericBounds { min: -0.5, max: 0.5 })
})?
```

For ratings `1.4` and `1.5`, this returns keys `0`, `0.5`, `1` with
counts `0`, `0`, `1`. The upper hard bound selects the bin `[1, 1.5)`.

## Limits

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
