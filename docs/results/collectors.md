# Reader collectors

Use the same `Index` and `Query` as [search](../search/syntax.md). These Blood APIs
evaluate live documents with the reader's analyzer, Boolean predicates,
allowed IDs, tag filters and numeric ranges. Each scan uses the existing
matcher one segment at a time. No collector reads stored document bodies.

For scores in a callback, rescoring or cancellation, see
[custom collectors](#custom-collectors-and-scoring). To keep several winners per keyword or
facet, use [top hits](../aggregation/top-hits.md).

## Count or visit matching IDs

Use `count` for the total or `visit_ids` to consume borrowed IDs in segment
and row order. Both validate the query even on an empty index, ignore offset
and limit and skip scoring. A zero boost keeps matching rows.

```blood
let query = tallyho.Query { clauses: [tallyho.Clause { field: "body", text: "red" }] }
let total = tallyho.count(index, query)?
let sample: Vec<str> = []
let visited = tallyho.visit_ids(index, query) { id =>
    sample.push(id.clone())
    sample.len() < 5
}?
```

The `str -> bool` callback borrows each stable ID. Clone it to keep it.
Returning `false` stops the visit. `visited` includes the ID that stopped it.
Compaction can change the order. Use [search](../search/syntax.md) for ranked results.

### Work per query

- With no clauses or filters, `count` returns the snapshot's live document
  count after planning. With just one exact tag filter, it counts matching
  ordinals and checks visibility where needed. On an all-live segment
  with one distinct value, the dictionary and ordinal count suffice.
  With [grouped tags or numeric ranges](../search/syntax.md#global-filters), at most
  one exact `tags` entry and no `allowed_ids`, `count` can intersect
  [column masks](../../tallyho/query/filters.blood) with visibility and count set
  bits. Other filter combinations and `visit_ids` check matching rows
  individually.
- A single required or optional clause without nodes can scan directly
  when it plans as `term` with one word. This includes raw terms and
  one-token phrases. A segment with no matching list contributes nothing.
  With exactly one list, both operations check visibility and filters
  only for its rows. [Block formats](../storage/postings.md#posting-blocks-from-version-2-onward) decode up to 128
  frequency records at a time and skip position deltas. [Legacy v1](../storage/postings.md#positional-postings-format-1)
  materializes and validates the list's frequencies before the first callback.
- For flat queries with at least two clauses, both operations use up to
  three bits per row (rounded to 64-bit words) when every clause plans as
  a single-word `term`, `prefix`, `regex`, `fuzzy` or `fuzzy_prefix` without
  field variants. Matches across fields and spellings count once per clause.
  Required clauses intersect. With no required clauses, optional clauses
  form a union, or all rows qualify if every clause is prohibited.
  Both operations remove prohibited matches and apply visibility and filters.
  On an unfiltered segment with all rows live, `count` counts set bits directly.
- Other queries, including a single term with overlapping field lists, use
  the general matcher. It keeps per-row state and limits [nested queries](../search/nested-execution.md)
  to 16,777,216 matching clause/row pairs per segment after filters.
  Exceeding that limit raises `Limit`, even for counts.

Both the bitmap path and the general matcher evaluate the entire segment
before its first callback. Expansion limits and posting checks still apply
to optional clauses even when required clauses determine membership.

### Early stopping and integrity checks

Blank scans and single-list exact matches can stop within a segment.
The direct scans need no row-sized result array. Planning still uses memory
for the query and allowed IDs. For mapped v2 and later segments, the
reader checks the whole posting list's CRC32 before decoding its first block.
Even an immediate stop pays for that check. In-memory lists skip this CRC.
The [mapped length cache](../search/execution.md) can supply position bounds, but
the collector still checks each posting in the decoded block before
visiting IDs. Dictionary frequencies include hidden rows.

Each decoded block undergoes row, frequency and last-position checks before
callbacks. Returning `false` on a direct scan skips decoding later blocks. All
paths skip later segments. If a later block or segment fails, earlier callback effects
remain visible. Use `verify` for a full integrity check.

## Collapse by a single value

```blood
let brands = tallyho.collapse(index, query, .Keyword("brand"))?
let years = tallyho.collapse(index, query, .Number("year"))?
```

`CollapsedPage` contains the snapshot `generation`, the matching document
count `total`, the distinct value count `groups`, and `hits` with one winner
per returned group. The winner and the order of winners follow [search
ranking](sorted.md). Offset and limit select a slice of the sorted winners. A
zero limit or offset at least the live document count skips ranking and still
counts documents and groups. Otherwise collapse checks every matching score
for finiteness, including rows with no group.

Keyword groups use exact tag strings across segment dictionaries. Repeating
the same tag on a document counts once. Two distinct values for that field on
a matching document raise `Invalid`. Numeric groups use signed 64-bit fast
keys. Repeated equal numbers form one group; distinct numbers on one matching
row also raise `Invalid`. A document missing the selected field or type
contributes only to `total`.

Collapse keeps at most 100,000 distinct groups and allows 16 MiB combined
for distinct key bytes (decimal text for numbers) and current winner IDs.
Exceeding either budget raises `Limit`. With ranking enabled it sorts all
group winners, even for small pages.

## Page through ranked hits

Use `pages` for the usual ranking. For multiple sort keys, including
keywords and JSON paths, use [`sorted_pages`](sorted.md#page-through-a-custom-order).
Both constructors pin the reader and share the same cursor API.

```blood
let query = tallyho.Query { sort: "year", tie_break: "votes", limit: 25 }
let cursor = tallyho.pages(move index, query)
defer tallyho.close(tallyho.into_index(move cursor))
loop {
    let page = tallyho.search_after(mut cursor)?
    if page.hits.is_empty() { break }
    for hit in page.hits {
        let doc = tallyho.get(tallyho.cursor_index(cursor), hit.id)?
        // Use doc here.
    }
}
```

`SearchCursor` owns the immutable reader and a copy of the query. Use
`cursor_index` to borrow that reader between calls. `into_index` consumes
the cursor and returns the reader for reuse or closing, even after an error.
The cursor is local to the process and has no serialized token.

The first `search_after` validates the query and requires offset zero.
Each `Page` includes the full match count and generation. Limit zero returns
an empty page with the count. After exhaustion, further calls return empty
pages. A failed scan leaves the cursor in place.

Each active page scans the snapshot again. The default limit is 10.
Ranked pages keep up to `limit` row addresses, scores and numeric keys
during the scan. The last row of the previous page sets the exclusive
boundary, including its stable ID as the final tie-break. The reader can
compare IDs in place and the page owns strings for the returned hits.
The retained set stays bounded by page size regardless of page depth.
The cursor pages through individual documents; collapse uses offset and limit.

### Continuing in another process

For a consistent export, stream all pages from one `th search-after` or
`th search-sorted-after` invocation. If a separate command reopens the
index, even a merge that preserves the documents and checkpoint can
change [physical scoring statistics](../search/scoring.md#tantivy-comparisons).
Continuing at the old offset can repeat a hit or miss one.

An application that controls index creation and writes can detect a
change without keeping a process open:

1. Assign each independent index a unique ID. Store it in the application
   [checkpoint](../indexing/transactions.md) and preserve it on every write.
   Assign a fresh ID before serving a restored, cloned or recreated index,
   or after any recovery that could reuse a generation.
2. Use `open_index` for every page. Switching to a different tag projection
   can change matches and sort order at the same generation. Read the ID
   with `payload(index)` and the generation with `stats(index)` on the
   **same reader** used for the search. Save both with the next offset,
   the complete query, sort keys and ranking version. Keep time inputs
   such as `decay.now` fixed across requests.
3. On continuation, open one reader, check both values on it and reuse the
   saved ranking inputs and next offset. The page size can change. If the
   identity or ranking inputs differ or cannot be verified, discard the
   previous pages and restart at offset zero. Otherwise use this reader
   for the page and any document lookups.

Two indexes can have the same generation and even identical `CURRENT`
bytes while their segment files differ. A path can also be reused.
`committed_generation(root)` and a separate `th payload` call can observe a
different publication from the search. If you cannot guarantee a unique
index ID, keep the reader pinned or save the complete result set.

## Rank across snapshots

Use `search_combined` for one page or `aggregate_tree_combined` for an
aggregation tree with `top_hits`. Both borrow the same linear vector, so
you can reuse the snapshots until you close them.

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

`CombinedPage` includes `generations` in input order, the exact `total` and
the paginated `hits`. The tree ignores page bounds and reads projected
fields from each winner's snapshot. Each call computes BM25 statistics
across the full corpus before ranking. One `allowed_ids` list applies to
every snapshot and filters matches only.

Supply 1–256 snapshots with matching schemas (including field order) and
equivalent analyzers. Empty snapshots participate in validation. Overlapping
live IDs return `Invalid`, even for excluded documents. Deletes apply within
their own snapshot.

Search scans exhaustively. For each pair, the overlap check enumerates the
cheaper ID directory. It charges work for all rows examined in partially
deleted [ordered ranges](../storage/flat.md) and bytes only for live IDs. Work and byte
limits apply across the request. Search retains up to 100,000 candidates
and 16 MiB of IDs, including candidates skipped by `offset`. Exceeding a
budget returns `Limit`.

`tantivy_stats` includes physical rows from partially live segments.
Positive `tantivy_slop` still uses each segment's physical document
frequencies for phrase matching. Rebuilding the corpus as one segment
can change phrase frequencies.

`aggregate_tree_shard` and `reduce_aggregation_trees` keep local scoring.
Combining already trimmed heaps cannot recover a discarded winner.

## Custom collectors and scoring

Use `tallyho.visit_ranked` to compute several metrics in one traversal or
`tallyho.search_custom` to filter and rank a page. Both borrow the reader and
query. Each callback receives a stable ID (`str`) and the ordinary query
score (`f64`) after boosts and recency decay. Clone the ID to keep it.

### Compute several metrics

```blood
let units: i64 = 0
let score_sum: f64 = 0.0
let count = tallyho.visit_ranked(index, query) { id, base =>
    units += tallyho.fast_number(index, id, "units")? ?? 0
    score_sum += base
    true
}?
```

The visitor sees each live match once in snapshot order, regardless of sort,
offset or limit. Compaction can change that order. Return `false` to stop;
the count includes that call. The matcher has already evaluated the current
segment, and scoring may have read statistics across the snapshot.

### Filter and rescore

```blood
let page = tallyho.search_custom(index, query) { id, base =>
    if tallyho.fast_number(index, id, "cost")? is .Some(cost) {
        .Some(base - cost.to_f64())
    } else {
        .None
    }
}?
```

Here `.None` drops documents without a cost. `.Some` accepts any finite
score, including negative values. NaN and either infinity fail with
`Invalid`, even for an empty page. `page.total` counts all accepted matches
before pagination. Filtering still runs with a zero limit or an offset
past the end.

The query's numeric sort key comes first, descending unless `ascending` is
set. Then come transformed score descending, numeric `tie_break` descending
and stable ID ascending. Missing numeric keys sort last. Use `.Some(base)`
to preserve the original score.

Both APIs propagate callback errors. Earlier callback effects remain visible.
Capture the same `index` to read [fast fields](../fields/fast-fields.md) by ID.
The collectors never fetch stored bodies. Call `tallyho.get` explicitly
when you need one, or [visit documents](../storage/packed.md#read-or-compare-documents)
after ranking to read just the page.

Matching uses one segment at a time plus query-wide scoring statistics.
Custom search keeps at most `min(live count, offset + limit)` candidates
with saturating addition, and keeps none for an empty window. Arbitrary
rescoring requires visiting every match, even when the requested page is small.

### Cancel a search

Create a fresh `stop = std.sync.WaitFlag.new()` for the request. Pass it
after `query` and before any callback. Signal `stop.notify_all()` from
another task or from the callback.

| Call | Successful result |
| --- | --- |
| `search_cancellable(index, query, stop)?` | `.Some(page)` with the exact total |
| `search_parallel_cancellable(index, query, stop)?` | `.Some(page)` with the exact total |
| `visit_ranked_cancellable(index, query, stop, visit)?` | `.Some(count)`, including a visit that returned `false` |
| `search_custom_cancellable(index, query, stop, score)?` | `.Some(page)` with the accepted total |

An already set flag returns `.None` before planning. Cancellation is
cooperative. Tallyho checks between segments. Depending on the plan,
it also checks during live term frequency counts, between posting
blocks or while collecting hits. A single phrase or JSON term can
finish matching and ranking a whole segment before the next check.
A checksum, expansion, sort or callback can also run to completion.
Observing the flag discards the page or count. Errors still propagate.

With `std.tasks.Tasks`, `search_parallel_cancellable` can split
[posting checks and counted ranking](../search/execution.md#parallel-counted-or).
Workers share the flag and all join before return. Completed errors
survive cancellation in storage order for posting checks and base
range order for ranking. Use `search_cancellable` without a task pool.
[`top_k_parallel`](../../tallyho/search/parallel_query.blood) takes no stop flag.
For cancellable hits, use a counted call and take `page.hits` on success.

Both [custom collectors](../../tallyho/results/custom.blood) may have called your
callback before cancellation. Keep results local and publish them only
on `.Some`. Returning `.None` from the scoring callback rejects just that
match; `.None` from the search cancels the whole result.
