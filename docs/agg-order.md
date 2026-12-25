# Order buckets by a child metric

Set `order_by` on a `terms`, `facet` or `multi_terms` spec in a
[named tree](aggregation-tree.md) to the name of a direct child.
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

The child can be `min`, `max`, `avg`, `sum`, `count`, `cardinality` or
`numeric_cardinality`. In the example, a document without a price still
counts toward the three-document minimum. A document with several prices
contributes each one to the average. A `count` child counts numeric values,
including repeats. To rank by parent document count, use `level.order` alone.

`order_direction` defaults to `desc`. Use `asc` for the lowest values first.
Both directions put buckets with no child values last. This also applies
to `count`: an absent metric has no row or sort value. Ties use ascending
bucket keys, with numeric comparison for numeric terms. For
[`multi_terms`](aggregation-tuples.md), ties compare each part in field
order using its field type. Integer minima and maxima retain all 64 bits.
Sums and averages use the reported floating-point values.

Reduction merges all shards before applying `min_doc_count`, ranking the
remaining buckets and taking `size`. You can change the ordering at reduction
time. The [collection limits](analytics.md#limits) still cover buckets
that fall outside the result. A sibling `top_hits` keeps its own sort
direction and size across collection and reduction.

The planner rejects a direction without `order_by`, a simultaneous
`level.order`, and references to other roots, grandchildren or non-scalar
children, even when reducing zero shards. The [ordering tests](../tallyho/agg_order_tests.blood)
cover shard merging, missing values and ties. The optional
[Tantivy comparison](aggregation-conformance.md) checks both directions
for child sums and the ordered hit IDs within each returned bucket.
