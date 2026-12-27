# Custom collectors and scoring

Use `tallyho.visit_ranked` to compute several metrics in one traversal or
`tallyho.search_custom` to filter and rank a page. Both borrow the reader and
query. Each callback receives a stable ID (`str`) and the ordinary query
score (`f64`) after boosts and recency decay. Clone the ID to keep it.

## Compute several metrics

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

## Filter and rescore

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
Capture the same `index` to read [fast fields](fast-fields.md) by ID.
The collectors never fetch stored bodies. Call `tallyho.get` explicitly
when you need one, or [visit documents](packed.md#read-or-compare-documents)
after ranking to read just the page.

Matching uses one segment at a time plus query-wide scoring statistics.
Custom search keeps at most `min(live count, offset + limit)` candidates
with saturating addition, and keeps none for an empty window. Arbitrary
rescoring requires visiting every match, even when the requested page is small.

## Cancel a search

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
[posting checks and counted ranking](execution.md#parallel-counted-or).
Workers share the flag and all join before return. Completed errors
survive cancellation in storage order for posting checks and base
range order for ranking. Use `search_cancellable` without a task pool.
[`top_k_parallel`](../tallyho/parallel_query.blood) takes no stop flag.
For cancellable hits, use a counted call and take `page.hits` on success.

Both [custom collectors](../tallyho/custom.blood) may have called your
callback before cancellation. Keep results local and publish them only
on `.Some`. Returning `.None` from the scoring callback rejects just that
match; `.None` from the search cancels the whole result.
