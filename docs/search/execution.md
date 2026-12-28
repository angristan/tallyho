# Search execution

`search` returns a page with an exact live total. `top_k` returns the same
ranked hits and can skip work needed only for that total. Both try
[posting intersection](#exact-intersection-for-ranked-must-queries) for two to eight required
exact terms, then [competitive execution](../../tallyho/search/competitive.blood)
for eligible disjunctions. Otherwise both use the general page scan;
`top_k` discards its total. Planning and decoding errors propagate.

With `std.tasks.Tasks`, use [`search_parallel` or `top_k_parallel`](#parallel-counted-or)
to check large posting lists concurrently. Only the counted API can also
split ranking across workers. Each phase falls back to serial execution.
For repeated single-term queries on immutable files, consider
[`search_cached_impacts` or `top_k_cached_impacts`](#impact-summaries-and-deep-pages).
Both can miss damage to previously validated postings.

Serial ranking uses one heap across segments. Its capacity `k` is the
smaller of the live document count and `offset + limit` (saturating addition). A zero limit
or an offset at or beyond the live count sets `k` to zero and disables
scoring. `search` still evaluates membership. For totals alone, see
[count and ID visits](../results/collectors.md#count-or-visit-matching-ids). See the [0.16 measurements](../benchmarks/parity-016.md) for
opening, first queries and warm searches after updates.

## Snapshot and scoring

When [opening a snapshot](../../tallyho/index/index.blood), the reader resolves
mapped segments newest first. Tombstones and newer versions hide older
rows with the same stable ID. A compact segment with every row visible
can omit the live mask. In-memory builders supply their own masks.

Freshly mapped segments with strictly increasing IDs, disjoint ID ranges
and no tombstones can resolve IDs directly. The reader orders the ranges
by their first ID, then searches within the selected range:

- [Numbered IDs](../storage/flat.md#reading-and-writing) give the row by subtraction
  after checking the prefix, digits and bounds.
- [Mapped rectangular IDs](../storage/packed.md#mapped-rectangular-core) share a
  prefix. After checking it, binary search compares the suffix bytes.
- Ordinary row directories with at least 1,024 rows can use a table of
  row numbers (`8 × rows + 12` bytes). The reader checks up to four slots
  starting at the ID's CRC-32 modulo twice the row count. It verifies
  each candidate by full equality. An empty slot proves a miss because
  insertion takes the first empty slot and the table never changes.
  A full window with no match falls back to binary search. Smaller
  ordered directories use binary search directly.

When updates overlap older ranges, the reader can still keep an initial
run of ordered compact segments and [mask the replaced rows](../storage/flat.md#reading-and-writing).
It maps the remaining live IDs to their row addresses. Duplicate IDs
within a segment still fail validation, even when a newer row hides them.

A partially visible compact base (flat or rectangular) keeps one
[hidden-row bitmap](../../tallyho/storage/flat.blood), one bit per row rounded up to
whole 64-bit words. Point lookups, postings and statistics share it.
Repeated replacements and tombstones hide a base row only once. Ordinary
directories can keep a per-row live array as well.

For each compact base field, the reader subtracts hidden lengths from
the physical total when at most half the rows are hidden. Otherwise it
sums surviving lengths. An [append refresh](../../tallyho/index/reader_delta.blood)
subtracts newly hidden rows unless a segment loses its last live row.
Then it recomputes totals, excluding retired segments even from physical
statistics, and drops their bitmaps. See the [totals tests](../../tallyho/index/base_lengths_tests.blood).

Ordinary mapped v2 or v3 segments can cache a contiguous `u32` token
count per physical row if they have live rows, at least 1,024 physical
rows and a nonempty dictionary whose terms all name one field.
Missing lengths stay zero. This array supports position checks, direct
scoring, dense scans, live frequency counts and bitmap construction.
Later formats store position extents separately; see [blocks](../storage/postings.md#posting-blocks-from-version-2-onward).

[BM25](scoring.md) normally uses live field totals across the snapshot.
For each scoring term, statistics collection skips fully hidden segments,
takes dictionary `df` on all-live segments and scans frequencies against
the live mask on partially live segments. Repeated lookups of the same
term ordinal count once per segment. Filters leave these statistics alone.
`tantivy_stats` uses physical rows, lengths and dictionary frequencies in
segments with any live rows. `tantivy_norms` independently rounds the row
length for scoring. Neither option changes visibility.

For [FST expansion](../../tallyho/postings/fst.blood), exact terms and prefixes
track a byte offset into the query, comparing ASCII directly and decoding
other UTF-8 characters as needed. Fuzzy searches keep an array of Unicode
scalars for edits and transpositions.

## Exact intersection for ranked Must queries

`search` and `top_k` intersect posting lists for flat queries with two to
eight `must` clauses, each a `term` or `raw_term` that plans to one exact
word. The query needs a nonzero limit and an offset below the live document
count. Every segment must use block postings (version 2 or later).

Named fields can differ. A fieldless term qualifies only on a schemaless
index where each segment's dictionary contains at most one field. Otherwise
a word could match multiple lists in the same segment, and counting lists
would give the wrong answer when another required word is absent.

`search_exhaustive` is the reference for scores and membership.

### Intersecting posting lists

The shortest list in each segment supplies candidate rows. Each other
cursor advances to the candidate or the next larger row. A cursor can skip
a frame whose last row is too small. The engine checks mapped list CRCs
when opening the cursors and validates the postings it decodes. Skipped
frames do not undergo full posting validation during search.

A missing list rules out the segment. For a common row, the usual live,
ID, tag and range checks determine membership. `search` counts every
accepted row, including those outside the page. Both APIs score all
accepted rows in clause order, including repeated terms, using the same
field statistics, term frequency options and length normalization as
`search_exhaustive`. Sort keys, ties and decay use the existing ranking
helpers. `top_k` discards the total.

Each list retains one frame of up to 128 frequencies and field lengths.
The intersection avoids allocating match state for every document. Dense
queries still decode most frames, and partially deleted segments can
require a separate frequency scan for live BM25 statistics.

## Competitive eligibility

The snapshot's default analysis must be equivalent to `Analyzer {}` and
every segment must be v2 or later. The input must contain one or more
`term` clauses, all `should` with zero slop. Repeats, field restrictions,
nonnegative finite boosts and pagination are supported. Nodes, explicit
sort or tie-break fields, allowed IDs (even an empty set), field weights,
`tantivy_f32: true` and any nondefault decay setting rule out competitive disjunctions.

The [ordered lexical scan](../../tallyho/search/ordered_query.blood) adds these
requirements:

- An untyped index of v2 or v3 segments, with disjoint ordered ID
  ranges or an ordered base followed by edits.
- A nonzero page budget and at most eight scoring clauses. Each names
  a field, analyzes to one token and has a positive boost for which
  `boost * 1024` is finite. A clause with `index_option: "basic"`
  disables the ordered path, including parallel collection.
- At least one live base segment with a [rectangular directory](../../tallyho/search/ordered_table.blood)
  or, for an unfiltered query on one field, cached field lengths.

The rectangular path supports different fields, exact tags, grouped
tag filters and numeric ranges. It gathers document frequencies before
applying the filters so they do not change BM25 scores. Filtered
disjunctions of optional terms outside that path use the general scan.
Required terms can still use posting intersection with filters, sorting
or decay.

The ordered collector computes one set of BM25 weights across the base
and newer segments. It masks superseded base rows before counting or
comparing scores. Base hits stay as `(range, row)` pairs. When an edit
can enter the page, the [merge](../../tallyho/writer/ordered_merge.blood) reuses
the heap's storage and compares tied rows by their IDs in the snapshot.
Both phases share the same `offset + limit` budget. Comparing ties
can temporarily reconstruct numbered IDs. Only returned hits retain
owned IDs. Sparse filtered terms can probe matching rows directly,
without allocating a score for every row in the table. Filtered searches
on the base and edits still check positions in losing blocks. So do
skewed disjunctions on a fully visible base table.

## Parallel counted OR

[`search_parallel(index, query)`](../../tallyho/search/parallel_query.blood) returns
a `Page` with the exact total. `top_k_parallel(index, query)` returns
`Vec<Hit>` and keeps ranking, the running cutoff and block pruning on the
caller. Both need `std.tasks.Tasks`. The [planner](../../tallyho/search/ordered_query.blood)
decides separately whether to split posting checks and counted ranking.

Both phases require an unfiltered, single-field [ordered query](#competitive-eligibility),
at least 65,536 live documents, four or more base ranges, a live base
with cached lengths and no live rectangular base. Each uses at most
eight workers, bounded by pool width and range count, and needs at least two.

**Posting checks (both APIs).** The query must need live frequencies
(one clause or `tantivy_stats: false`). Multi-clause queries also need
an edited base without direct ID lookup. The planner samples up to
eight evenly spaced base ranges in storage order. At least two sampled
ranges must have mapped flat lengths and a qualifying list of at least
16 KiB each:

- On a partially live range, a matching list qualifies for live counting.
- On an all-live range, the query must have one clause and require the
  [primary check](impact.md#reusing-a-validated-summary). The list needs
  an impact summary and dictionary frequency of at least 4,096.
  Top-only checks also require prior position validation.

Workers resolve contiguous slices including edits, once per distinct
field and token per segment. The size threshold only selects workers.
The first worker allocates the result for all segments and transfers it
to the caller. Other workers need temporary term arrays for at most
one batch of 256 base ranges, even if thousands of edits precede them.
The caller merges the arrays in storage order and computes global BM25
weights in the original order. This phase has no limit of 256 **hits**
or frequency balance requirement.

**Counted ranking only.** `search_parallel` can split the union even
when posting checks stayed serial. It requires:

- Two to eight clauses and `1 ≤ k ≤ 256`.
- The largest global clause frequency (live or physical as requested)
  is at least one eighth of the live document count and at most 16 times
  the smallest nonzero frequency.
- Every base range has live rows, cached lengths and a hidden-row bitmap
  if partially live. At least two clauses have positive candidate counts
  per range. Their summed dictionary frequencies exceed `rows / 16`.
  Repeated clauses count separately.

Workers count their ranges and keep up to `k` hits each. The caller sums
counts, merges by score and stable ID, then handles overlapping edits
serially before paging. See [cancellation](../results/collectors.md#cancel-a-search)
and the [parallel query tests](../../tallyho/search/parallel_query_tests.blood).

## Sparse counted OR

The serial [ordered union](../../tallyho/search/ordered_search.blood) can count
each live row once and score only rows matching multiple clauses.
It uses this shortcut on paged segments of at most 65,536 rows when
summed dictionary frequencies are at least 256 and between `rows / 128`
and `rows / 16` inclusive. Every posting must have frequency one and
every single-clause score bound must lose to the full heap from earlier
ranges. Otherwise it uses ordinary windows. It checks positions even
on hidden rows. Repeated clauses contribute separately in query order.

## Reusing live counts

On a partially visible ordered segment, the first live-frequency pass
checks every posting against its field length. Paged and rectangular
readers can remember successful validation for the first 32,768 term
ordinals in at most 4 KiB per segment. This survives append refreshes of
the same mapping. On a later scan the reader can skip blocks with no
hidden rows and subtract hidden matches in the others. For widely spaced
postings it decodes the block instead of scanning more visibility words
than postings.

The reader also keeps up to 64 [live counts](../../tallyho/index/ordered_visibility.blood)
per eligible segment. Each eight-byte atomic slot holds a term ordinal,
a live count (24 bits for paged lists, 17 for rectangular tables)
and optional length bounds. A collision
evicts the old entry. Larger counts go uncached. A change to a segment's
visibility clears its counts and the [capacity and live count](impact.md#reusing-a-validated-summary)
stored together for each impact list. Other segments keep their entries.
A fresh reader starts with empty tables.

For a paged list where every frequency is one, a complete scan can record
the shortest **visible** field length. When a later search reaches that
list with a full heap, it scores that length using the current statistics,
norms and boost. If the score cannot beat the heap's worst hit, the
[single-list collector](../../tallyho/search/ordered_search.blood) can skip the
range and still add its exact live count. A tie loses because all earlier
base ranges precede it in ID order. Overlapping edits still compete by ID.
Scans that omit blocks cannot establish a minimum.

An unfiltered [rectangular table](../../tallyho/search/ordered_table.blood) with
one active list can record the shortest field length per frequency
(1–4), capped at 63. Higher frequencies disable this bound. Hidden rows
can loosen the bound but never enter the live count. If every bound
loses under the current scoring settings, a later search can skip
decoding the list after checking its CRC and still use the exact count.

## Impact summaries and deep pages

Opening a posting cursor checks the entire mapped list CRC. The
live-frequency pass can supply that check within the same query.
For a single unfiltered term, an [impact summary](../../tallyho/postings/impact.blood)
keeps up to 32 rows per term frequency. The reader can use a complete
summary at any depth. The current writer requires at least 4,096 matches
and keeps at most 64 × 32 rows, so at least one group is truncated.
For `k > 32`, the best possible omitted score from each truncated group
must lose to a full heap from earlier ranges. A tie loses by ID.
If the summary cannot prove the cutoff, the reader scans the primary list.

By default, impact ranking can skip the primary CRC only for `k ≤ 32`
with direct ID lookup and all segments fully live with cached lengths.
`search_cached_impacts(index, query)` (exact total) and
`top_k_cached_impacts(index, query)` (hits only) can also reuse a
validated live count on edited snapshots and deep pages. Both still
check the summary CRC and cutoff. Falling back to the primary list
checks its CRC. Use these options only with immutable files.

## Single-list and dense OR scans

Use `verify` for full integrity checks. Skipping payloads during a search
relies on immutable files and checked metadata.

The collector tries these scans for unfiltered
`search` and `top_k` requests on v2 or v3 segments after the ordered
paths decline the query. Tags, tag filters and ranges can use the ordered
table path when eligible. Filtered queries never reach these scans.

A segment can contain deleted or superseded rows. The
[collector](../../tallyho/search/dense.blood) chooses by the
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

Both scans read [frequency frames](../storage/postings.md#posting-blocks-from-version-2-onward) of up to 128 postings.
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

### What `top_k` can skip

`search` scans all frames for its exact total. Once the shared heap fills,
`top_k` can skip a single-list frame if its BM25 ceiling falls strictly
below the worst retained score. For dense OR it sums the current frame
ceilings in cursor order. If the sum loses, the scan jumps just past the
earliest remaining frame end. It checks final positions in discarded
portions of already decoded frames and can skip whole unopened payloads.

Equality never justifies a jump: a later hit can win by a smaller stable
ID. Both scans compare tied IDs before offering a hit to the heap.

## Block-Max MaxScore

Each cursor holds block bounds and at most one decoded block of frequencies.
A window spans at most 128 row IDs and ends before any cursor needs its
next block. With `k > 0`, every participating list is essential until the
heap fills. Afterward, the worst retained score is the threshold.

For a block with maximum frequency `f`, the BM25 term factor is at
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
earliest possible row comes later, `top_k` can defer decoding that block.
The cursor keeps the block for later windows where it could contribute.

Exact pages separately count the live union once per row, including
windows with no essential lists. `top_k` omits this count and can jump to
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
Across all competitive paths, `pruned_windows` counts decisions to omit
ranking, including jumps over multiple windows. The counters
`scored_rows`, `sparse_windows` and `dense_windows` count
live candidates and nonempty candidate windows. Dense OR also increments
`dense_windows` for each window with live hits. The single-list scan
counts scored rows without recording sparse or dense windows.

## Exhaustive execution

The public `search_exhaustive` method starts with the general scan and
disables four shortcuts that `search` and `top_k` can use: recent
pages, the filter collector, sparse nested queries and the single-phrase
scan. All three methods can use the direct and bitmap scans below.

For a filter-only query with ordinary ranking, the
[filter collector](../../tallyho/query/filters.blood) can count matching bits
and return IDs in ascending order. On disjoint ordered segments it
skips complete bitmap words before the requested offset. On overlapping
segments it compares IDs in a heap. With an ordered base, only its first
`offset + limit` visible matches need to compete with edits.
An explicit allow-list of at most
one eighth of the live rows can probe the ID directory directly.

[Exhaustive search](../../tallyho/search/search.blood) can avoid a match record per
row for a single required or optional clause without nodes. It chooses
per segment, so different segments can take different paths.

- **Direct scan.** A lexical clause with one planned word looks up that
  word. No lists means zero hits. One list already has unique rows, so
  the collector checks visibility and filters on each posting and uses
  its checked field length and frequency for BM25 when scoring. Multiple
  lists require the general matcher.
- **[Bitmap union](../../tallyho/search/term_union.blood).** A nonlexical clause
  with a named field and no field variants can use this path for planned
  `prefix`, `fuzzy`, `fuzzy_prefix`, `regex`, `term_set` and `text_range`.
  The first list allocates one bit per physical row, rounded up to whole
  `u64` words. Each expansion sets bits in the same array. The collector
  visits set bits in row order, checks visibility and filters, and counts
  each surviving row once. Its base score is the clause boost.

With no sort, tie-break or decay field, equal bitmap scores rank by stable
ID. In a mapped segment with strictly increasing IDs, only the first `k`
surviving matches can enter the global heap. The collector still counts
later matches. On all-live segments without filters or allowed IDs, it
can count whole bitmap words with `popcount` once that cutoff is reached
or whenever `k` is zero. Other ranking options keep the bitmap and use
the ordinary row collector.

Remaining cases use `match_rows`, which starts with visibility and filter
checks for every row. Flat queries require every `must`, reject any `not`
and require a `should` match only when optional clauses exist and there
are no required clauses. Queries with nodes use the
[nested matcher](nested-execution.md).
