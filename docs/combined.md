# Rank across snapshots

Use `search_combined` for one page or `aggregate_tree_combined` for an aggregation tree with `top_hits`. Both borrow the same linear vector, so you can reuse the snapshots until you close them.

```blood
let shards = Vec.new_linear<Index>()
defer shards.drain_with { move index => close(move index) }
shards.push_linear(open_index("east")?)
shards.push_linear(open_index("west")?)

let query = Query { clauses: [Clause { text: "fox" }], limit: 10 }
let page = search_combined(shards, query)?
let tree = AggregationTree { specs: [
    AggSpec { name: "best", level: Level { kind: "top_hits", size: 3 } },
] }
let buckets = aggregate_tree_combined(shards, query, tree)?
```

`CombinedPage` includes `generations` in input order, the exact `total` and the paginated `hits`. The tree ignores page bounds and reads projected fields from each winner's snapshot. Each call computes BM25 statistics across the full corpus before ranking. One `allowed_ids` list applies to every snapshot and filters matches only.

- Supply 1–256 snapshots with matching schemas (including field order) and equivalent analyzers. Empty snapshots participate in validation. Overlapping live IDs return `Invalid`, even for excluded documents. Deletes apply within their own snapshot.
- Search scans exhaustively. For each pair, the overlap check enumerates the cheaper ID directory. It charges work for all rows examined in partially deleted [ordered ranges](flat.md) and bytes only for live IDs. Work and byte limits apply across the request. Search retains up to 100,000 candidates and 16 MiB of IDs, including candidates skipped by `offset`. Exceeding a budget returns `Limit`.
- `tantivy_stats` includes physical rows from partially live segments. Positive `tantivy_slop` still uses each segment's physical document frequencies for phrase matching. Rebuilding the corpus as one segment can change phrase frequencies.
- `aggregate_tree_shard` and `reduce_aggregation_trees` keep local scoring. Combining already trimmed heaps cannot recover a discarded winner.
