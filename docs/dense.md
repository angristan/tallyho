# Single-list and dense OR scans

[Competitive execution](execution.md) tries these scans for unfiltered
`search` and `top_k` requests on v2 or v3 segments after the ordered
paths decline the query. Tags, tag filters and ranges can use the ordered
table path when eligible. Filtered queries never reach these scans.

A segment can contain deleted or superseded rows. The
[collector](../tallyho/dense.blood) chooses by the
number of cursors opened in that segment. Missing terms add no cursor;
repeated clauses can open the same list more than once.

- **One cursor:** any density and a positive planned boost suffice.
  A fieldless query can resolve to just one list.
- **Two to eight cursors:** the first planned clause must name a field.
  Every cursor must use that field, have a positive boost and positive
  average field length, and cover at least a quarter of the physical
  rows (`4 * df >= rows`).
- **Otherwise:** the segment uses Block-Max MaxScore. This includes
  later formats, which check positions against separate extents, and
  plans with zero scoring capacity, which set boosts to zero.

Both scans read [frequency frames](blocks.md) of up to 128 postings.
A single list needs no union: the scan checks the last position even for
hidden rows, then scores only live postings. For an exact page it adds
the number of live postings to the total.

Dense OR processes up to 512 row IDs at a time and keeps one decoded
frame per cursor, retaining any suffix across windows. The first posting
for a row supplies its field length and [BM25 norm](scoring.md). Positive
length marks membership even if the score rounds to zero. Later postings
check their last position against that length and add contributions in
query order. The collector applies the live mask when draining the window,
so a hidden row can accumulate a score but never enters the heap or total.
Each occupied live slot counts once.

## What `top_k` can skip

`search` scans all frames for its exact total. Once the shared heap fills,
`top_k` can skip a single-list frame if its BM25 ceiling falls strictly
below the worst retained score. For dense OR it sums the current frame
ceilings in cursor order. If the sum loses, the scan jumps just past the
earliest remaining frame end. It checks final positions in discarded
portions of already decoded frames and can skip whole unopened payloads.

Equality never justifies a jump: a later hit can win by a smaller stable
ID. Both scans compare tied IDs before offering a hit to the heap.
See [performance](performance.md) for measurements.
