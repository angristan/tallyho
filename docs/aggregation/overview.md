# Aggregating search results

Call `aggregate(index, query, request)?` on the same snapshot as search.
It uses every live document that matches the query, even when the page is
empty. Filters still apply. Each output bucket contains its full path and
count. Parents appear immediately before their descendants. From the CLI,
pass `{"aggregation":{"levels":[{"kind":"terms","field":"topic"}]}}` to
`th aggregate INDEX` on stdin. Add `query` alongside `aggregation` to
restrict the matches.

Use a [named tree](trees.md) for sibling metrics, `top_hits`,
`filter`, `filters`, `missing`, [tuple buckets](terms-and-tuples.md#tuple-buckets-in-named-trees) or
[ordering by a child metric](terms-and-tuples.md#order-buckets-by-a-child-metric). Use [multi_collect](multi-collect.md)
to return the search page alongside chains and a tree.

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

## Counting documents and values

Set `multiple: true` on a numeric schema field to index several values.
By default, each range or histogram bucket counts a document once. Child levels see
the entire document once per matching parent. For example, prices
`[2, 12, 2]` enter buckets `0` and `10` at interval 10. A `stats` child on
`price` reports `count: 3` and `sum: 16` under each bucket.

Set `count_values: true` on a `range`, `histogram` or `date_histogram`
level to count every matching value, including duplicates. Each match
passes the entire document to every child. In the example above, bucket
`0` now counts two matches and its `stats` child reports `count: 6` and
`sum: 32`. Bucket `10` is unchanged. Overlapping ranges count each match
independently. The option defaults to `false` and other level kinds reject it.

Nested counts multiply: two matches in a parent and three in its child
send the document to each grandchild six times. Each visit consumes work.
A `terms` child still counts each distinct value once per visit, and
`top_hits` can return the same document several times. `min_doc_count`
applies to the resulting bucket count.

- **terms** counts a document once for each distinct value.
  Keyword values are case-sensitive. [Numeric terms](terms-and-tuples.md#numeric-terms)
  compare by value, including dates and booleans. A document with several tags can
  enter several branches, so child counts can add up to more than the parent count.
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
  For F64 fields use [fractional histograms](histograms.md#nested-f64-histograms)
  with `interval_f64`. See [histogram bounds](histograms.md#counts-and-bounds) for
  offsets, clipping and filling empty bins per parent.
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
  By default empty ranges are omitted. `min_doc_count: .Some(0)` includes
  every declared range, even with no matches. A positive minimum filters
  the counts after shard reduction. Empty buckets count toward `max_buckets`.
  The same rules apply to [tree parents](trees.md) and nested
  ranges. An empty parent can have [empty metric rows](compatibility.md#empty-results),
  empty child ranges or extended histogram bins.

For example, a price of 10 enters both `under 20` and `10 and up`. A price
of 20 enters only the second bucket.

```blood
let prices = Level { kind: "range", field: "price", ranges: [
    BucketRange { key: "under 20", to_value: .Some(20) },
    BucketRange { key: "10 and up", from_value: .Some(10) },
] }
```

Only `facet` accepts a nonempty `prefix`. Leave `interval` at 1 except
for fixed integer and date histograms. Ranges and histograms use fixed
ordering and reject a nonzero `size` or nonempty `order`.

## Selecting terms and facets

For each parent, Tallyho combines all shards before applying these options:

1. `min_doc_count` drops children below the requested bucket count,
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
as a stored keyword. Typed requests accept replacements for Keyword
and numeric terms (including Bool and Date). Use a string in the field's
original units, such as `"0"` for a U64. Children see the original fields.
Omit `missing` to skip absent values. To count absence separately, use
[missing_bucket](selections.md#missing-fields) or a [tree selection](selections.md#select-documents-in-a-named-aggregation-tree).
The tree's `missing` bucket can also select documents by absence of an
indexed field without a fast column, including an indexed JSON root.

## Terminal metrics

A metric must be the last level. Its path ends with the field name.
Numeric metrics include repeated values, except for `numeric_cardinality`.

- `stats` reports the number of present numeric values in `count`, typed
  `min` and `max`, and floating-point `sum` and `avg`. The accumulator
  preserves integer totals until conversion to `f64`, which can round.
- `min`, `max`, `sum`, `avg` and `count` report the same sample count and
  only the selected statistic. Unselected extrema are absent and unselected
  floating-point fields are zero.
- `cardinality` reports the exact number of distinct tag values in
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
keep their counts. Most metrics omit the row when there are no samples.
See [value counts](metrics.md#count-fast-field-values) and [metric options](metrics.md#supply-a-missing-value-to-a-metric)
for zero counts and missing-value substitutes. A range or histogram can
still emit empty buckets when explicitly requested.

### Limit exact metrics

Set `max_values` on a metric level to bound the values it retains **per
parent bucket**. For example, this `th aggregate INDEX` request counts the
distinct priorities across all matches and fails if it finds a third:

```json
{"aggregation":{"levels":[{"kind":"numeric_cardinality","field":"priority","max_values":2}]}}
```

| Metric | What counts | Default | Maximum |
| --- | --- | ---: | ---: |
| `cardinality`, `numeric_cardinality` | Each distinct key once per parent | 100,000 | 200,000 |
| `percentiles` | Every sample, including repeated values | 1,000,000 | 2,000,000 |

These are also shared limits. Levels at or below the default share the
default allowance across all parents. A level above the default can use
the larger allowance. **All** levels together must stay within the maximum
for their metric family, including across collectors in
[multi-collect](multi-collect.md). For example, two cardinality metrics
with `max_values: 150000` cannot each retain 110,000 distinct keys.

Zero and unsupported level kinds return `Invalid`. Exceeding a limit
returns `Limit` without partial results. The engine keeps exact keys and
samples, so larger limits may cost more memory. The other [limits](#limits)
still apply. [Capacity tests](../../tallyho/metrics/exact_capacity_tests.blood)

## Typed numeric fields

`aggregate` and `aggregate_shard` read the schema on a typed index.
If you built a plain index with `typed_document`, pass the same schema to
`typed_aggregate` or set `Level.numeric_type` explicitly. On a plain
index `terms` reads tags by default. Numeric metrics default to signed
integer keys, which gives incorrect results for U64 and F64.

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
On a registered schema, each linear level requires a [fast field](../fields/fast-fields.md)
and any explicit type must match. Use `date_histogram` for Date and `facet`
for Facet or FacetEscaped. Both `terms` and `cardinality` accept Keyword,
Facet, FacetEscaped, Ip, IpMapped, Bytes and whole Text strings with
fast access enabled. For a registered `Json`
field with `fast: true`, use a [path and scalar domain](../fields/json-fast.md#aggregate-an-exact-path)
in `Level.json` and leave `field` empty.
Numeric fields support `terms` and `numeric_cardinality`. Bool supports
those two levels, `count` and `value_count`. Bool metrics resolve to
`numeric_type: "bool"` with or without `missing`. For compatibility,
a Bool field or JSON Bool selector also accepts `"i64"` on these three
metrics. On raw columns, specify `"bool"` to reject keys outside 0 and 1.
Dates use signed milliseconds. For F64
histograms set `interval_f64` and leave `interval` at 1. The query still
uses the normal Query API, including `typed_filter` and `typed_range`.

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

Use disjoint live documents and apply the same search criteria on each
shard. You can restrict the base query's `allowed_ids` to IDs local to
that shard. The linear reducer checks the aggregation levels and leaves
query consistency and document ownership to the caller.

For plain indexes built with `typed_document`,
use `let request = typed_aggregation(schema, request)?` before collecting
and reducing. With schema-bearing shards, reduction infers omitted types
from a typed shard and checks all shards against the resolved request.
The original kinds of each selected field must also agree across typed
shards. For example, a `Date` and an `I64` can share a key encoding but
cannot be merged. This check includes empty shards and ignores unrelated
fields. For `Level.json`, also keep the exact sequence of decoded keys
and scalar kind unchanged.

With no shards, `reduce_aggregations([], request)` validates the request
and can emit empty ranges and extended histogram bins. The reducer infers
F64 from `interval_f64` and U64 from unsigned histogram bounds when the
type is omitted. Each range level can infer its type from its
bounds, even if the first range is unbounded. Mixing bound types within
a level or contradicting an explicit type returns `Error.Invalid`.
Without bounds or a schema, ordinary numeric levels default to signed integers.
JSON selectors supply their own scalar kind, including with zero shards.
Set `numeric_type` explicitly for unsigned or floating-point fields in
that case, or call `typed_aggregation` first to check the schema.

Reduction merges numeric totals, variance accumulators,
distinct sets and raw percentile samples before computing metrics and
applying `size`. Floating-point totals and variance statistics can round
differently across shard layouts. You can reuse the shards with different
`order`, `min_doc_count`, `size`, histogram extensions, `max_buckets` and
`max_values`. The reducer checks `max_values` again on the union of keys
or the concatenated samples. Keep `count_values`, `missing`, range order
and percentile order identical. A mismatch returns `Error.Invalid`.

[Named trees](trees.md) also check the fields and effective
text analysis used by selections and, for positive-size `top_hits`, the
base ranking query. Even empty shards participate. Keep selection queries
identical, including their own `allowed_ids`. A count-only `top_hits`
(`size: 0`) still requires compatible explicit sort field types across
shards, even though it needs no scores.

With zero shards, tree reduction checks filter structure and operand
limits but defers field access and tokenization checks until collection
against an index.

## Limits

Use one to eight levels. Field names follow query syntax. Each field name
and prefix can occupy up to 1,024 bytes. `max_buckets` defaults to 10,000
and accepts 1 through 100,000. It counts every path before trimming, including
parents, metric rows and generated empty buckets. Filling runs only
under surviving parents. A range level accepts 1 to 1,024 ranges with keys
of at most 1,024 bytes each. A percentile level accepts 1 to 1,000 ranks.
The [exact metric limits](#limit-exact-metrics) count repeated contributions
to overlapping buckets separately. The 16 MiB budget covers bucket paths, distinct
keys and eight bytes per requested percentile per populated group.

Collection holds matches for one segment at a time. It allows 16,777,216
visits to fields, keys and range checks and 256 MiB of visited names and
keys. Repeated numeric values consume work even when they enter the same bucket.
Reduction accepts up to 100,000 shards, charges their combined original
visits and bytes plus validation and merge work, and applies the path, sample
and entry limits to the merged groups.
JSON predicates and [path levels](../fields/json-fast.md#aggregate-an-exact-path)
share 10,000,000 JSON work units across the request. This includes
lookups, repeated visits and the UTF-8 bytes of each selected string.
Reduction charges the combined JSON work spent on all shards.
Exceeding a budget returns `Error.Limit` without partial results. A malformed
request, including a zero bucket limit, returns `Error.Invalid`.

Query planning has separate limits: 8,192 field variants, 16 MiB of
expanded input and 16 MiB of planned output. In a tree or
[multi-collect](multi-collect.md) request, the base query and all tree
selections share these limits per index.

See the [typed aggregation tests](../../tallyho/aggregation/typed_aggregate_tests.blood)
for numeric edge cases and shard compatibility. The optional
[Tantivy comparison](../testing/aggregation-conformance.md) covers shared cases.
Use `count_values: true` to match Tantivy's range and histogram counts
when several values from one document fall in the same bucket.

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
