# Select documents in a named aggregation tree

Use `filter`, `filters` or `missing` at the root of a [tree](aggregation-tree.md)
or under any bucket. Each selection sees only live base-query matches in
its parent. Its children see the whole document once per matching bucket.

Pass this request to `th aggregate-tree INDEX` to split two overlapping
lists of IDs and count documents without a price in each group:

```json
{
  "tree": {
    "specs": [
      {"name":"groups", "level":{"kind":"filters"}, "filters":[
        {"name":"first", "query":{"allowed_ids":["a","b"]}},
        {"name":"second", "query":{"allowed_ids":["b","c"]}}
      ], "other":"rest"},
      {"name":"unpriced", "parent":0, "level":{"kind":"missing","field":"price"}},
      {"name":"chosen", "level":{"kind":"filter"}, "filter":{"allowed_ids":["b"]}}
    ]
  }
}
```

With live IDs `a`, `b`, `c` and `d`, only `b` lacking a price:

- `filters` emits `first`, `second` and `rest` in that order, with counts
  2, 2 and 1. `b` contributes to both lists. The optional `other` bucket
  gets only `d`, which matches neither query. Use unique [filter names](filter-buckets.md)
  within each spec, including `other`.
- `missing` uses the field name as its key. The path
  `["groups","first","unpriced","price"]` has count 1. The corresponding
  counts under `second` and `rest` are 1 and 0.
- `filter` takes one query and uses the key `match`. The independent root
  `["chosen","match"]` counts `b` once.

Put `filter`, `filters` and `other` on the spec. Put `field` on the `missing`
level. It checks indexed presence (`exists`, or root existence for indexed
JSON), falling back to [fast_exists](fast-exists.md) for fast-only fields.
Zero, empty text, an empty keyword and an indexed empty JSON object count
as present. A registered schema rejects unknown and stored-only fields.

## Empty buckets and ordering

Omit `level.min_doc_count` or set it to `0` to emit every declared key,
including `other`, even with no matches or zero shards. Tallyho fills
empty keys only under parents that survive trimming. An empty selection
can have empty selection children; metrics without values emit no row.
Set `min_doc_count` to `1` to omit empty branches. Any positive minimum
applies to each merged count. A document matching a discarded filter
still stays out of `other`.

Selections have fixed order and reject `size` above zero, `order` and
`order_by`. To rank groups within a selection, add a grouping child such
as [tuple buckets](aggregation-tuples.md) and see [ordering by a direct
scalar metric](agg-order.md).

## Validation without shards

`reduce_aggregation_trees([], tree)` checks every `filter` and every
entry in `filters`, even if `min_doc_count` removes all buckets. It
checks query controls, Boolean nodes, clause options, operands and size
limits. For example, a malformed regex or repeated phrase position
returns `.Invalid`; a JSON path longer than 32 keys returns `.Limit`.

With no shard, Tallyho cannot check field access or run the field
analyzer. A term containing two words can pass this check because a raw
tokenizer can keep it as one token. An empty index still has an analyzer
and may have a schema, so it runs full query planning.

## Execution and limits

The tree allows 64 selection queries total. Each `filter`, `missing` and
entry in a nonempty `filters` list uses one slot. `other` uses none.
Encoded filter declarations and filter-list keys share a 16 MiB limit.
On each index, the base query and all selections, including generated
`missing` queries, share the [planning budgets](plan-budgets.md).

With selections, each segment costs one work unit per physical row for
the base query plus one per selection query, including deleted rows.
Tallyho reuses membership across parents. Collection, overlapping branches
and empty-key generation also spend the 16,777,216 work units. Collected
buckets before trimming and generated keys count toward `max_buckets`.
[Multi-collect](multi-collect.md) shares these budgets across collectors.

Each `filter` or `filters` query can use [global filters](query.md#global-filters)
such as `tag_filters` and excluded ranges to narrow its bucket.
Pagination never limits membership. `top_hits` children use the base
query's scores. Even a [scored JSON term](json-lexical.md) inside a
selection only filters documents. All leaves share
the tree's limit of 100,000 retained hits.

Use disjoint live documents, compatible schemas and the same base search
on all shards. Keep selection queries, names, order and `other` identical.
You can change `min_doc_count` at reduction. [Shard checks](aggregation-tree.md#combining-shards)
distinguish indexed and fast-only `missing` checks. An explicit
`fast_exists` alone ignores indexing. JSON presence and scalar comparisons
allow different analyzers; JSON token predicates require equivalent
analysis. See the [conformance checks](aggregation-conformance.md)
for how the tests compare these counts with Tantivy.
