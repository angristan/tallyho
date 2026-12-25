# Aggregating search results

Call `aggregate(index, query, request)?` on the same snapshot as search.
It uses every live document that matches the query, even when the page is
empty. Filters still apply. Each output bucket contains its full path and
count. Parents appear immediately before their descendants.

```blood
let request = Aggregation { levels: [
    Level { kind: "terms", field: "topic" },
    Level { kind: "histogram", field: "price", interval: 10 },
    Level { kind: "stats", field: "rating" },
] }
let buckets = aggregate(index, query, request)?
```

For example, the path `["books", "-10", "rating"]` summarizes ratings for
documents tagged `books` with at least one price between −10 and −1 inclusive.

Set `multiple: true` on a numeric schema field to index several values.
Each range or histogram bucket counts a document once. Child levels see
the entire document once per matching parent. For example, prices
`[2, 12, 2]` enter buckets `0` and `10` at interval 10. A `stats` child on
`price` reports `count: 3` and `sum: 16` under each bucket.

- **terms** counts a document once for each distinct keyword value.
  Values are case-sensitive. A document with several tags can enter several
  branches, so child counts can add up to more than the parent count.
- **facet** groups keyword paths by direct child. With `prefix: "/art"`,
  `/art/print` and `/art/print/wood` both contribute to `/art/print`.
  A document contributes once to that child and its descendants in the
  aggregation, even if it carries both tags. `/art` and `/artist/print`
  contribute nothing. Use `""` (default) or `"/"` for the root. Paths
  start with `/` and contain nonempty components separated by `/`.
  Malformed tags are ignored; malformed prefixes are invalid.
- **histogram** groups signed or unsigned integers by a positive signed
  interval (default 1).
  Keys are decimal lower edges in ascending numeric order. The upper edge
  is exclusive. A lower edge may fall below the smallest signed integer.
- **date_histogram** reads signed Unix milliseconds. Set a positive
  `interval` in milliseconds for fixed buckets aligned to the Unix epoch.
  For UTC calendar buckets, leave `interval` at 1 and set `calendar` to
  `"second"`, `"minute"`, `"hour"`, `"day"`, `"week"`, `"month"`, `"quarter"` or
  `"year"`. Weeks start on Monday. Quarters start on January 1, April 1,
  July 1 and October 1. Keys are decimal Unix milliseconds at the start of
  each bucket, in chronological order. A key can fall below `i64.MIN`.
- **range** checks each number against every named range. The lower bound
  is inclusive and the upper bound exclusive. Omit either bound to leave
  that end open. If both are present, `from_value` must be less than
  `to_value`. Use unique, nonempty keys. Results follow declaration order.

For example, a price of 10 enters both `under 20` and `10 and up`. A price
of 20 enters only the second bucket.

```blood
let prices = Level { kind: "range", field: "price", ranges: [
    BucketRange { key: "under 20", to_value: .Some(20) },
    BucketRange { key: "10 and up", from_value: .Some(10) },
] }
```

Only `facet` accepts a nonempty `prefix`. Leave `interval` at 1 except
for fixed histograms.

## Selecting terms and facets

For each parent, Tallyho combines all shards before applying these options:

1. `min_doc_count` drops children below the requested document count,
   along with their descendants. Zero (default) and one both keep every
   observed bucket. Tallyho never creates buckets for unseen keys.
2. `order` sorts the remaining children. Use `"count_desc"` (default),
   `"count_asc"`, `"key_asc"` or `"key_desc"`. Both count orders break ties
   by ascending key. An empty order uses the default.
3. `size` keeps the first N children. Zero (default) keeps all.

On a `terms` level, set `missing` to group documents that have no value
for the field. For example, this JSON level returns up to ten topics
with at least two matching documents each, in ascending key order:

```json
{"kind":"terms","field":"topic","missing":"unknown","min_doc_count":2,"order":"key_asc","size":10}
```

In Blood, use `min_doc_count: .Some(2)` and `missing: .Some("unknown")`. Documents with a real
`unknown` keyword share the same bucket and child metrics. An empty
string is a present keyword and is also a valid replacement. The
replacement can occupy up to 65,536 bytes and consumes the same budgets
as a stored keyword. Typed requests require an indexed Keyword field
for this option. Omit `missing` to skip documents without a value.

## Terminal metrics

A metric must be the last level. Its path ends with the field name.
Numeric metrics include repeated values, except for `numeric_cardinality`.

- `stats` reports the number of present numeric values in `count`, typed
  `min` and `max`, and floating-point `sum` and `avg`. The accumulator
  preserves integer totals until conversion to `f64`, which can round.
- `min`, `max`, `sum`, `avg` and `count` report the same sample count and
  only the selected statistic. Unselected extrema are absent and unselected
  floating-point fields are zero.
- `cardinality` reports the exact number of distinct keyword values in
  `count`. Use `numeric_cardinality` for distinct numeric values. Each
  parent has its own set.
- `extended_stats` adds population `variance` and `std_deviation` to
  `stats`. With two or more values it also reports `variance_sampling`
  and `std_deviation_sampling`, using the sample divisor `count - 1`.
- `percentiles` accepts finite ranks from 0 to 100 inclusive. The bucket's
  `percentiles` array follows request order, including repeated ranks.
  Tallyho sorts all present values and interpolates linearly at zero-based
  position `rank * (count - 1) / 100`. The position and result use `f64`.
  Interpolation preserves all bits of integer and date samples until the
  final rounding. For values 0, 2, 2 and 4, the following
  level returns `[1.5, 2.0, 4.0]`:

```blood
let summary = Level { kind: "percentiles", field: "n", percentiles: [25.0, 50.0, 100.0] }
```

By default, a missing field skips that level and its descendants. Parents
keep their counts. Empty groups produce no buckets.

## Typed numeric fields

`aggregate` and `aggregate_shard` read the schema on a typed index.
If you built a plain index with `typed_document`, pass the same schema to
`typed_aggregate` or set `Level.numeric_type` explicitly. A plain index
has no type information. Omitting the type there treats each stored key
as a signed integer, which gives incorrect metrics for U64 and F64.

```blood
let request = Aggregation { levels: [
    Level { kind: "range", field: "price", ranges: [
        BucketRange { key: "under 5", to_f64: .Some(5.0) },
    ] },
    Level { kind: "extended_stats", field: "units" },
] }
let rows = typed_aggregate(index, schema, query, request)?
```

For F64 prices and U64 units, this returns the exact unsigned extrema
in `min_u64` and `max_u64` on the child bucket. The equivalent explicit
request sets `numeric_type: "f64"` on the first level and `"u64"` on the
second. These options also work in JSON.

| Numeric type | Extrema | Range bounds |
| --- | --- | --- |
| `"i64"` (plain default) | `min`, `max` | `from_value`, `to_value` |
| `"u64"` | `min_u64`, `max_u64` | `from_u64`, `to_u64` |
| `"f64"` | `min_f64`, `max_f64` | `from_f64`, `to_f64` |

Use bounds of the selected type. Float bounds and inputs must be finite.
Use named ranges for floats; `histogram` requires integers. Schema checks
require an indexed field, a matching explicit type and a compatible level.
`date_histogram` requires Date, `facet` requires Facet, and `terms` and
`cardinality` accept Keyword, Facet, Ip or Bytes. Dates use signed
milliseconds. Bool supports `count` and `numeric_cardinality` only.
Text fields cannot be aggregated. The query still uses the normal Query
API, including `typed_filter` and `typed_range`.

All metrics use the original units. Unsigned extrema and distinct counts
remain exact above 2⁵³. Sums, averages, percentiles and variance statistics
use `f64` and can round or underflow. Float sums use compensated addition;
numeric cardinality treats both signs of zero as one value. A requested
result outside the finite floating-point range returns `Error.Limit`.
An `avg` request can succeed even when the sum would overflow.

## Combining shards in Blood

```blood
let shards: Vec<ShardAggregation> = []
shards.push(aggregate_shard(left, query, request)?)
shards.push(aggregate_shard(right, query, request)?)
let buckets = reduce_aggregations(shards, request)?
```

Use disjoint live documents and the same query on each shard. The caller
ensures both conditions. For plain indexes built with `typed_document`,
use `let request = typed_aggregation(schema, request)?` before collecting
and reducing. With schema-bearing shards, reduction infers omitted types
from a typed shard and checks all shards against the resolved request.

With no shards, `reduce_aggregations([], request)` validates the request
and returns no buckets. Each range level can infer its type from its
bounds, even if the first range is unbounded. Mixing bound types within
a level or contradicting an explicit type returns `Error.Invalid`.
Without bounds or a schema, numeric levels default to signed integers.
Set `numeric_type` explicitly for unsigned or floating-point fields in
that case, or call `typed_aggregation` first to check the schema.

Reduction merges numeric totals, variance accumulators,
distinct sets and raw percentile samples before computing metrics and
applying `size`. Floating-point totals and variance statistics can round
differently across shard layouts. You can reuse the shards with different
`order`, `min_doc_count`, `size` and `max_buckets` values. Keep all other
level options identical, including `missing`, range order and percentile
order. A mismatch returns `Error.Invalid`.

`tallyho/typed_aggregate_tests.blood` covers signed JSON compatibility,
unsigned limits, float overflow, small deviations, typed ranges, histogram
ordering, schema validation and shard compatibility.

## Limits

Use one to eight levels. Field names follow query syntax. Each field name
and prefix can occupy up to 1,024 bytes. `max_buckets` defaults to 10,000
and accepts 1 through 100,000. It counts every path before trimming, including
parents and metrics. Cardinality sets share a separate limit of 100,000
entries. A range level accepts 1 to 1,024 ranges with keys of at most
1,024 bytes each. A percentile level accepts 1 to 1,000 ranks and retains
at most 1,000,000 samples across all groups, including repeated contributions
to overlapping buckets. The 16 MiB budget covers bucket paths, distinct
keys and eight bytes per requested percentile per populated group.

Collection holds matches for one segment at a time. It allows 16,777,216
visits to fields, keys and range checks and 256 MiB of visited names and
keys. Repeated values consume work even when they enter the same bucket.
Reduction accepts up to 100,000 shards, charges their combined original
visits and bytes, and applies the path, sample and entry limits to the
merged groups.
Exceeding a budget returns `Error.Limit` without partial results. A malformed
request, including a zero bucket limit, returns `Error.Invalid`.

## Segment columns

Opening or building a segment creates columns from row metadata. Numeric
fields use sparse 64-row pages. Each page stores a presence bitmap and a
minimum. Values occupy zero to eight bytes each, depending on the largest
difference from the minimum. Counting the set bits before a row locates
its position among populated rows. Pages with repeated values also store
a 32-bit cumulative value count per populated row. This preserves duplicates
even when all values on a page are equal. Zero and both signed extremes
remain distinct from absence.

Each keyword field stores one dictionary per segment and a sequence of
32-bit ordinals for each populated row. Repeated values on the same row
share one entry. Aggregation groups by the keyword itself across segments
because ordinals are local to a dictionary. The original metadata stays
available to header readers.
