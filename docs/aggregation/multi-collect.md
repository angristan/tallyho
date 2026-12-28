# Collect hits, counts and buckets in one search

Call `multi_collect(index, request)` with a `MultiRequest`. The result is a
`MultiResult` with a `page`, an ordered vector of linear `aggregations` and
an optional `tree`. All collectors see the same live matches. `page.total`
counts them all. Offset and limit apply only to `page.hits`.

```blood
let result = multi_collect(index, MultiRequest {
    query: Query { limit: 5 },
    aggregations: [
        NamedAggregation { name: "teams", aggregation: Aggregation {
            levels: [Level { kind: "terms", field: "team", size: 10 }],
        } },
        NamedAggregation { name: "prices", aggregation: Aggregation {
            levels: [Level { kind: "stats", field: "price" }],
        } },
    ],
    tree: .Some(AggregationTree { specs: [
        AggSpec { name: "categories", level: Level { kind: "facet", field: "category" } },
        AggSpec { name: "best", parent: .Some(0), level: Level { kind: "top_hits", size: 2 } },
    ] }),
})?
```

`result.aggregations[0]` is a `NamedBuckets` with `name: "teams"` and
`buckets` in the same order as `aggregate`. Linear aggregation names must
be unique ASCII identifiers (letters, digits and underscores,
no leading digit) of at most 1024 bytes. A registered schema resolves each
level as in `aggregate_shard`. For an external schema, pass the result of
`typed_aggregation` as the sibling's `aggregation`.

## Named tree and top hits

Pass one [named aggregation tree](trees.md) with up to 64 specs.
Tree names are independent of linear aggregation names. `result.tree` is
`.Some(rows)` in the same depth-first order as `aggregate_tree`, including
`.Some([])` when the tree produces no rows. Omit the tree for `.None`;
the JSON request and response then omit the field. Omit both collectors
to request just the page.

In the example, each category gets up to two hits, even with `query.limit: 0`
or a page offset beyond the last match. A `top_hits` level inherits the
query ranking. Set its numeric `field` and optional `order` (`"asc"` or
`"desc"`, default `"desc"`) to override the primary sort key. Set `size: 0`
to keep the bucket count and an empty hit list. With a zero page limit,
only positive-size `top_hits` levels require ranking. Omit `order` when
inheriting the query sort. Tallyho validates explicit numeric selectors
even at size zero and on an empty index. For a positive size it scans
each leaf's sort values once per matching document across parents.

For example, use `typed_json_scored_term(schema, "meta", ["x"], "red")?`
in `query.clauses` to rank by BM25 for `red` at that JSON path. With
`limit: 0`, `page.hits` stays empty and the example's `best` leaves
still return the same scores as an unpaginated search. This works with
both [JSON postings and projection scans](../fields/json-lexical.md). The same
clause in a tree filter affects membership only.

## Selections and tuple buckets

Use the tree for `filter`, `filters`, `missing` and [multi_terms](terms-and-tuples.md#tuple-buckets-in-named-trees).
For example, count pairs among documents with no price:

```blood
let result = multi_collect(index, MultiRequest {
    query: Query { limit: 0 },
    tree: .Some(AggregationTree { specs: [
        AggSpec { name: "unpriced", level: Level { kind: "missing", field: "price" } },
        AggSpec { name: "pairs", parent: .Some(0), fields: ["brand", "color"],
                  level: Level { kind: "multi_terms", size: 5 } },
    ] }),
})?
```

`page.total` includes all live matches. The first tree row counts missing
prices, including documents without a brand or color. Only complete pairs
appear below it, once per distinct combination per document. The five most
frequent pairs appear first, with ties in ascending tuple order. Use
[child metric ordering](terms-and-tuples.md#order-buckets-by-a-child-metric) on `terms`, `facet` or `multi_terms`
to rank by a direct scalar child.

Selection queries affect only their own branches. `filters` can overlap;
`other` includes parent documents matching none of the listed queries.
Selections retain zero counts by default. Set `level.min_doc_count` to 1
to omit them. See [tree examples and limits](trees.md).

## Execution and limits

The base query and all tree selections share [planning budgets](../search/syntax.md#query-planning-limits).
When the tree ranks hits, the encoded base query also has a 16 MiB limit.
JSON scoring statistics, base matching, selections and
[path aggregations](../fields/json-fast.md#aggregate-an-exact-path) share
[10,000,000 JSON work units](../fields/json-fields.md#limits) across segments.

The engine plans the base query once, collects required scoring statistics once
and matches it once per segment. Each tree selection query runs separately
once per segment without scoring. The engine reuses membership across
parents. With selections, each physical row (including deleted rows)
costs one work unit for the base plus one per selection query. The tree
allows 64 queries total: one per `filter`, `missing` or `filters` entry.
`other` uses no extra query. For each accepted base row, the engine increments
the total, offers the row to the search heap when the page needs hits,
and updates the linear collectors and tree.
Only the final score of a ranked match must be finite. A rejected branch or
a zero boost can discard an overflowing intermediate score.

Each collector keeps its untrimmed buckets across segments, so size cuts
use global counts. The request accepts up to 64 linear aggregations alongside
the tree. The request's `max_buckets` defaults to 100,000 and accepts
1–100,000. Each collector's own cap defaults to 10,000. Both caps apply
before trimming and
when generating empty ranges, selections and histogram bins. Internal
roots and name maps use no bucket slots. Name maps still cost path bytes.

Linear aggregations and the tree share 16,777,216 work units,
256 MiB of charged input, 16 MiB for paths, distinct keys, retained tree
hit IDs and percentile outputs. They also share the
[exact metric limits](overview.md#limit-exact-metrics): by default
100,000 distinct entries and 1,000,000 samples. Setting `max_values` on
individual levels can raise the combined ceilings to 200,000 entries
and 2,000,000 samples. Range keys have a separate combined 16 MiB cap.
Tree filter declarations
have their own 16 MiB allowance. Tuple combinations and their encoded
keys consume shared work and bytes before trimming. These counters bound collector
growth. The tree can retain up to 100,000 hits across its buckets. The page
heap and matcher follow ordinary search. Invalid requests fail with
`.Invalid`, unsupported tree parents with `.Unsupported` and exceeded budgets
with `.Limit`. Errors return no partial results.
