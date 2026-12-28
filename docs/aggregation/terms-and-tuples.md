# Terms and tuple buckets

Use [numeric terms](#numeric-terms) for one exact fast-field value or
[tuple buckets](#tuple-buckets-in-named-trees) for combinations of fields.
Both can have children and support [metric ordering](#order-buckets-by-a-child-metric).
Only `terms` can report [omitted counts](#exact-terms-metadata).
For typed keys without children, use [numeric buckets](histograms.md#standalone-numeric-buckets)
or the [standalone tuple collector](#standalone-tuple-collector).

## Numeric terms

A registered schema selects the type automatically. For example,
this request groups by a U64 field and sums `units` within each group:

```blood
let request = Aggregation { levels: [
    Level { kind: "terms", field: "batch", order: "key_asc", missing: .Some("0") },
    Level { kind: "sum", field: "units" },
] }
let rows = aggregate(index, Query {}, request)?
```

A document with batch values `[10, 2, 10]` contributes once to `2` and
once to `10`. Its units contribute once in each group. A document without
a batch joins the `0` group alongside documents with a real zero. Omit
`missing` to skip documents without a value. Child levels always read
the document's original fields.

### Types and labels

On a schemaless index, `terms` reads keywords by default. Set
`numeric_type` explicitly to read a numeric column. Use `"i64"` for raw
signed numbers. For projected documents, select the encoding used when
writing the field, or pass the schema to `typed_aggregation`.

| Field | `numeric_type` | `missing` string and output key |
| --- | --- | --- |
| I64 | `i64` | Signed decimal integer |
| U64 | `u64` | Unsigned decimal integer through `18446744073709551615` |
| Date | `i64` | Signed UTC milliseconds since the Unix epoch |
| F64 | `f64` | Finite number; both signed zeros share a key |
| Bool | `bool` | `false` or `true` |

Supply `missing` as a string in the field's original units. The collector
validates it even when no documents match. F64 literals have a 320-byte
limit. Bucket paths contain strings; float labels use JSON number formatting.

### Ordering and reduction

`key_asc` and `key_desc` compare numeric values, with `false` before `true`
in ascending order. Both `count_desc` (the default) and `count_asc` break
ties by ascending numeric key. Shard reduction combines counts and children
before applying `min_doc_count` and `size`. The bucket budget includes
groups that these options remove.

Use the same resolved type and identical `missing` string on every shard.
Keyword and signed integer terms are incompatible even if their labels
look identical.

## Exact terms metadata

Set `terms_metadata: true` on a `terms` level to see how much the result left out.
For example, send this request to `th aggregate INDEX`:

```json
{"aggregation":{"levels":[{"kind":"terms","field":"topic","size":1,"min_doc_count":2,"terms_metadata":true}]}}
```

With counts of 5 for `a`, 3 for `b` and 1 for `c`, the first row reports
`sum_other_doc_count: 4`. The size limit excludes `b` and the minimum excludes
`c`. The next row has `path: ["a"]` and `count: 5`.

- Identify a summary by the presence of `sum_other_doc_count`, including zero.
  Its `count` is always zero. The summary precedes the ordinary buckets, even
  when none survive. No term string is reserved.
- The summary path is the parent path (at the root, `[]`). In a named tree it
  also includes the aggregation name, for example `["topics","a","colors"]`.
  Only retained parents get child summaries. A linear child summary shares
  its parent's path, so check the metadata field before indexing rows by path.
- Each omitted bucket contributes its full count. A document with several
  distinct terms can contribute more than once. Repeating one value in the
  same document counts once. A configured `missing` key follows ordinary
  bucket rules and combines with matching literal values.
- `doc_count_error_upper_bound` is zero. Tallyho merges all buckets before
  applying the minimum, order and size. You can enable metadata at reduction
  time. A size of zero keeps every bucket that meets the minimum.

Each summary uses one `max_buckets` slot in addition to the collected buckets,
including those omitted from the result. Shared work and output limits apply.
Omit the option or set it to false to keep the original output. Other level
kinds, including `facet` and `multi_terms`, reject the option.

## Tuple buckets in named trees

Use `multi_terms` in a [named tree](trees.md). Put `fields`
on the spec in key order. Pass this request to `th aggregate-tree INDEX`
to find the five most frequent brand and color pairs in each department
and sum `units` for each pair:

```json
{
  "tree": {
    "specs": [
      {"name": "departments", "level": {"kind": "terms", "field": "department"}},
      {"name": "pairs", "parent": 0, "fields": ["brand", "color"],
       "level": {"kind": "multi_terms", "size": 5, "min_doc_count": 2}},
      {"name": "units_sold", "parent": 1, "level": {"kind": "sum", "field": "units"}}
    ]
  }
}
```

A pair can have the path `["departments","shoes","pairs","[\"Acme\",\"red\"]"]`.
Parse the last string as JSON to recover `["Acme","red"]`. Each tuple occupies
one path element, so a child metric appends `["units_sold","units"]` to that
path. JSON escaping preserves embedded quotes, commas and empty strings.

### Which documents count?

For both tuple APIs, supply 2–8 distinct field names of at most 1,024
bytes each. Schemaless indexes read keyword tags. Typed indexes accept
[fast fields](../fields/fast-fields.md); enable `fast` explicitly for text. A `Json`
root needs a path and scalar type and cannot serve as a dimension.

A document missing any requested field contributes no tuple. Values
combine across fields regardless of input order: two
brands and three colors yield six pairs. Repeated values count once per
document, and each child sees that document once per distinct pair.

In tree paths, all key parts are strings. Text and keyword values keep their original
spelling, facets keep their full path, bytes use lowercase hexadecimal and
IP addresses use canonical address text. Integers use exact decimal digits,
dates use signed Unix milliseconds, floats use round-trip decimal strings
and booleans use `true` or `false`.

### Ordering and limits

The default `count_desc` and `count_asc` break ties by ascending tuple key.
`key_asc` and `key_desc` compare parts in field order using their field types.
For example, numeric `9` precedes `10` in ascending order, and IP addresses
sort by family and address bytes.

To find the five pairs with the most units sold, add `"order_by": "units_sold"`
to the `pairs` spec alongside `fields` in the example above. Leave `level.order`
unset.

After merging shard counts and child metrics, each parent filters observed tuples by
`min_doc_count`, orders them and keeps up to `size` buckets. Omitting `size`
or setting it to zero keeps all qualifying tuples. The tree's bucket,
work and byte limits apply during collection, even for tuples later dropped
by these filters. A small `size` cannot bound a large product.

## Order buckets by a child metric

Set `order_by` on a `terms`, `facet` or `multi_terms` spec in a
[named tree](trees.md) to the name of a direct child.
Pass this request to `th aggregate-tree INDEX` on stdin to return up to
five topics with at least three matching documents, highest average price
first.

```json
{
  "tree": {"specs": [
    {
      "name": "topics",
      "level": { "kind": "terms", "field": "topic", "size": 5, "min_doc_count": 3 },
      "order_by": "average_price",
      "order_direction": "desc"
    },
    {
      "name": "average_price",
      "parent": 0,
      "level": { "kind": "avg", "field": "price" }
    }
  ]}
}
```

The child can be `min`, `max`, `avg`, `sum`, `count`, `cardinality`,
`numeric_cardinality` or [`value_count`](metrics.md#count-fast-field-values). In the example,
a document without a price still counts toward the three-document minimum.
A document with several prices
contributes each one to the average. A `count` child counts numeric values,
including repeats. To rank by parent document count, use `level.order` alone.

`order_direction` defaults to `desc`. Use `asc` for the lowest values first.
Both directions put undefined metrics last. With no samples, `value_count`
sorts as zero. `count` has no row or sort value unless you enable
[`tantivy_metrics`](compatibility.md#empty-results), in which case it also sorts
as zero. Ties use ascending bucket keys, comparing
numeric terms numerically and tuple parts in field order by type. Integer minima and maxima retain all 64 bits.
Sums and averages use the reported floating-point values.

Reduction merges all shards before applying `min_doc_count`, ranking the
remaining buckets and taking `size`. You can change the ordering at reduction
time. The [collection limits](overview.md#limits) still cover buckets
that fall outside the result. A sibling `top_hits` keeps its own sort
direction and size across collection and reduction.

The planner rejects a direction without `order_by`, a simultaneous
`level.order`, and references to other roots, grandchildren or non-scalar
children, even when reducing zero shards. The [ordering tests](../../tallyho/aggregation/agg_order_tests.blood)
cover shard merging, missing values and ties. The optional
[Tantivy comparison](../testing/aggregation-conformance.md) checks both directions
for child sums and the ordered hit IDs within each returned bucket.

## Standalone tuple collector

Call `multi_terms(index, query, request)?` to rank tuples across all live
matches. Query filters apply. Scores, offset and page size have no effect.

```blood
let request = MultiTerms { fields: ["color", "price"], size: 5 }
let buckets = multi_terms(index, query, request)?
```

On a typed index, a document with colors `red` and `blue` and integer prices
`[2, 2, 10]` contributes to four buckets. It adds one to each count, including
the bucket with key `[.Keyword("red"), .I64(2)]`. A document without a price
contributes nothing. Values combine across fields regardless of input order.

Use the [same dimensions and combinations](#which-documents-count) as
in a tree. Each `MultiTermBucket` has a `key` of typed values in request
order and a `count` of matching documents.

Buckets sort by descending count. Ties sort by the first differing field,
ascending, using numeric order for numbers and byte order for encoded tags.
`size` defaults to 10. Set it to 0 to return all buckets.

### Limits

- `max_buckets` limits distinct tuples before trimming. It defaults to
  10,000 and accepts 1–100,000.
- `max_work` limits the sum of distinct combinations per document. It
  defaults to 16,777,216 and accepts 1–16,777,216. Two documents with the
  same four combinations use eight units of work and four buckets.
- The collector reads at most 16,777,216 column values from complete
  matches, including repeated numbers. It allows 256 MiB of encoded tag
  input and 16 MiB of encoded tags in returned keys, counting repetitions.

The collector checks each dimension against the remaining budget before
multiplying and visits one tuple at a time. Exceeding a limit returns
`Error.Limit` without partial results. A zero work or bucket budget returns
`Error.Invalid`.
