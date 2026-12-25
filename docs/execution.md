# Exact disjunction execution

`competitive(index, query, exact)` handles one or more optional exact terms
on a v2 snapshot with the default analyzer. Field restrictions, repeated
terms, nonnegative boosts and pagination are supported. Other query shapes,
filters, allowed IDs, explicit sorting, timestamp tie breaks, recency and
legacy segments return `None` so the caller can use `search_exhaustive`.
Invalid input and decoding errors propagate.

## Block-Max MaxScore

Each clause opens one cursor per matching field in dictionary order.
The cursor holds block bounds and at most one decoded block of frequencies.
`term_bytes` checks the mapped list before the planner uses its bounds.
The collector checks block ordering, decoded counts, row endpoints, frequency
ceilings and final positions. Skipped blocks rely on the immutable index and
its checked metadata. Full integrity verification remains a separate operation.

One heap retains `offset + limit` hits (capped by the live document count)
across all segments. BM25 uses live statistics for the entire snapshot.
Before the heap fills, every participating list is essential. Afterward,
the worst retained score is the threshold.

A window spans at most 128 row IDs and ends before any cursor needs its next
block. For a block with maximum frequency `f`, the BM25 term factor is at
most `2.2 * f / (f + 0.3)`: the length penalty is at least 0.3 and the
factor increases with frequency. The collector inflates this factor by
`1 + 1e-12` before multiplying by the same nonnegative IDF and boost.
The margin covers rounding in the small fixed number of operations on
bounded integer frequencies. The remaining products and sums use the
same order as scoring, so monotonic floating-point rounding preserves
the bound. An infinite ceiling prevents pruning.

In query order, a list joins the nonessential set only if adding its bound
keeps that set's sum strictly below the threshold. A competitive row must
therefore match an essential list. Equality can still win by stable ID.
The collector marks live candidates, then scores them in clause and field
order including contributions from nonessential lists. Up to 32 candidates
use a sparse list of offsets. Denser windows scan the membership array.

Scoring stops at the last live candidate in the window. If a weak list's
earliest possible row comes later, top-k can defer decoding that block.
The cursor keeps the block for later windows where it could contribute.

Exact pages separately count the live union once per row, including
windows with no essential lists. Top-k omits this count and can jump to
the next block boundary or list start when every active list loses.
It exposes only the hits. Both paths use the shared heap comparator and
page extraction.

Even a large jump in row IDs crosses at most one block per cursor. Each
active list limits the jump to the end of its current block, and each
inactive list limits it to its next possible match. Advancing one header
preserves the ordering checks and avoids a directory search with `seek_block`.

`competitive_execution` returns the page and counters for tests.
`decoded_blocks` and `skipped_blocks` count cursor blocks during collection;
statistics collection can also read frequencies in segments with deletions.
`pruned_windows` counts decisions to omit ranking, including jumps over
multiple windows. `scored_rows`, `sparse_windows` and `dense_windows` count
candidates and nonempty candidate windows.
