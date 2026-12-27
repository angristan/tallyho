# Search execution

`search` returns a page with an exact live total. `top_k` returns the same
ranked hits and can skip work needed only for that total. Both try
[posting intersection](exact-intersection.md) for two to eight required
exact terms, then [competitive execution](../tallyho/competitive.blood)
for eligible disjunctions. Otherwise both use the general page scan;
`top_k` discards its total. Planning and decoding errors propagate.

Use `top_k_cached_impacts(index, query)` only with immutable segment
files. It returns hits like `top_k`, but a repeated single-term query on
an edited snapshot can skip the primary postings and miss damage since
validation. Keep `top_k` for the usual on-access checks.

One heap spans all segments. Its capacity `k` is the smaller of the live
document count and `offset + limit` (saturating addition). A zero limit
or an offset at or beyond the live count sets `k` to zero and disables
scoring. `search` still evaluates membership. For totals alone, see
[count and ID visits](count.md). See measurements of [in-memory search](performance.md),
[search after updates](benchmarks/performance-09.md) and [cold reads](benchmarks/cold-09.md).

## Snapshot and scoring

When [opening a snapshot](../tallyho/index.blood), the reader resolves
mapped segments newest first. Tombstones and newer versions hide older
rows with the same stable ID. A compact segment with every row visible
can omit the live mask. In-memory builders supply their own masks.

Freshly mapped segments with strictly increasing IDs, disjoint ID ranges
and no tombstones can resolve IDs directly. The reader orders the ranges
by their first ID, then searches within the selected range:

- [Numbered IDs](flat.md#reading-and-writing) give the row by subtraction
  after checking the prefix, digits and bounds.
- [Mapped rectangular IDs](packed.md#mapped-rectangular-core) share a
  prefix. After checking it, binary search compares the suffix bytes.
- Ordinary row directories with at least 1,024 rows can use a table of
  row numbers (`8 × rows + 12` bytes). The reader checks up to four slots
  starting at the ID's CRC-32 modulo twice the row count. It verifies
  each candidate by full equality. An empty slot proves a miss because
  insertion takes the first empty slot and the table never changes.
  A full window with no match falls back to binary search. Smaller
  ordered directories use binary search directly.

When updates overlap older ranges, the reader can still keep an initial
run of ordered compact segments and [mask the replaced rows](flat.md#reading-and-writing).
It maps the remaining live IDs to their row addresses. Duplicate IDs
within a segment still fail validation, even when a newer row hides them.

The snapshot caches field totals and flags for segments with any or all
rows live. A mapped v2 or v3 segment also gets a contiguous `u32` token
count per physical row if it has at least one live row, at least 1,024
physical rows and a nonempty dictionary whose terms all name one field.
Missing lengths stay zero. This array supports position checks, direct
scoring, dense scans, live frequency counts and bitmap construction.
Later formats store position extents separately; see [blocks](blocks.md).

[BM25](scoring.md) normally uses live field totals across the snapshot.
For each scoring term, statistics collection skips fully hidden segments,
takes dictionary `df` on all-live segments and scans frequencies against
the live mask on partially live segments. Repeated lookups of the same
term ordinal count once per segment. Filters leave these statistics alone.
`tantivy_stats` uses physical rows, lengths and dictionary frequencies in
segments with any live rows. `tantivy_norms` independently rounds the row
length for scoring. Neither option changes visibility.

## Competitive eligibility

The snapshot's default analysis must be equivalent to `Analyzer {}` and
every segment must be v2 or later. The input must contain one or more
`term` clauses, all `should` with zero slop. Repeats, field restrictions,
nonnegative finite boosts and pagination are supported. Nodes, explicit
sort or tie-break fields, allowed IDs (even an empty set), field weights
and any nondefault decay setting rule out competitive disjunctions.

The [ordered lexical scan](../tallyho/ordered_query.blood) adds these
requirements:

- An untyped index of v2 or v3 segments, with disjoint ordered ID
  ranges or an ordered base followed by edits.
- A nonzero page budget and at most eight scoring clauses. Each names
  a field, analyzes to one token and has a positive boost for which
  `boost * 1024` is finite.
- At least one live base segment with a [rectangular directory](../tallyho/ordered_table.blood)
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
can enter the page, the [merge](../tallyho/ordered_merge.blood) reuses
the heap's storage and compares tied rows by their IDs in the snapshot.
Both phases share the same `offset + limit` budget. Comparing ties
can temporarily reconstruct numbered IDs. Only returned hits retain
owned IDs. Sparse filtered terms can probe matching rows directly,
without allocating a score for every row in the table. Filtered searches
on the base and edits still check positions in losing blocks. So do
skewed disjunctions on a fully visible base table.

On a partially visible ordered segment, the first live-frequency pass
checks every posting against its field length. Paged and rectangular
readers can remember successful validation for the first 32,768 term
ordinals in at most 4 KiB per segment. This survives append refreshes of
the same mapping. On a later scan the reader can skip blocks with no
hidden rows and subtract hidden matches in the others. For widely spaced
postings it decodes the block instead of scanning more visibility words
than postings.

The reader also keeps up to 64 [live counts](../tallyho/ordered_visibility.blood)
per eligible segment. Each eight-byte atomic slot holds a term ordinal,
a 24-bit count (including zero) and an optional minimum length. A collision
evicts the old entry. Larger counts go uncached. A change to a segment's
visibility clears its counts and the [capacity and live count](impact.md#reusing-a-validated-summary)
stored together for each impact list. Other segments keep their entries.
A fresh reader starts with empty tables.

For a paged list where every frequency is one, a complete scan can record
the shortest **visible** field length. When a later search reaches that
list with a full heap, it scores that length using the current statistics,
norms and boost. If the score cannot beat the heap's worst hit, the
[single-list collector](../tallyho/ordered_search.blood) can skip the
range and still add its exact live count. A tie loses because all earlier
base ranges precede it in ID order. Overlapping edits still compete by ID.
Scans that omit blocks cannot establish a minimum.

Opening a posting cursor checks the entire mapped list CRC, even if all
its blocks later lose. The live-frequency pass can supply that check
within the same query. For `search` and `top_k`, an [impact search](impact.md)
can skip the primary list only with direct ID lookup and all segments
fully live with cached field lengths. Otherwise both check the primary
CRC and can reuse previous position checks. For an unfiltered single term,
`top_k_cached_impacts` can also reuse a validated live count when the
summary covers the page. It still checks the summary CRC and cutoff.
If the cutoff fails, the primary cursor checks the primary CRC.

When the ordered paths decline an unfiltered query, each segment first
tries the [single-list or dense OR scan](dense.md).
Other segments use Block-Max MaxScore, including segments with separate
position extents. Skipped payloads rely on the immutable index and checked
metadata. Use `verify` for full integrity checks.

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
[filter collector](../tallyho/filters.blood) can count matching bits
and return IDs in ascending order. On disjoint ordered segments it
skips complete bitmap words before the requested offset. On overlapping
segments it compares IDs in a heap. With an ordered base, only its first
`offset + limit` visible matches need to compete with edits.
An explicit allow-list of at most
one eighth of the live rows can probe the ID directory directly.

[Exhaustive search](../tallyho/search.blood) can avoid a match record per
row for a single required or optional clause without nodes. It chooses
per segment, so different segments can take different paths.

- **Direct scan.** A lexical clause with one planned word looks up that
  word. No lists means zero hits. One list already has unique rows, so
  the collector checks visibility and filters on each posting and uses
  its checked field length and frequency for BM25 when scoring. Multiple
  lists require the general matcher.
- **[Bitmap union](../tallyho/term_union.blood).** A nonlexical clause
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
