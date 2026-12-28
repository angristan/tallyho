# Single-list impacts for ordered segments

`impact.blood` builds a bounded secondary posting list from the ordinary
position blocks and row lengths. It stores frequencies, lengths and row
ordinals. Every query computes BM25 with its own global statistics and
boost. No scores or search results are persisted.

## Why the top k is exact

For a fixed term frequency, increasing field length cannot raise BM25.
This holds for the actual floating-point operations: the numerator is
constant, the positive denominator is nondecreasing, and IDF and boost
are nonnegative. Tantivy's decoded norm is also nondecreasing.

Within each frequency, retain the first 32 pairs in `(length, row)` order.
An omitted row at the cutoff length loses any score tie to all retained
rows of that length. It could beat a **shorter** retained row by ID if
their scores round to the same value. When a shorter row was retained,
require a strict drop in the fully boosted score from one token below
the cutoff to the cutoff. Also require a strict drop from the cutoff
to one token above it, ruling out ties with longer omitted rows.
These checks cover norm collisions, subnormal boosts and other
rounded ties. They are conservative even when the adjacent length
never occurs.

For `k = offset + limit`, a truncated group with at least `k` visible
retained rows and the required strict drops has enough candidates.
On a direct-ID snapshot with all segments fully live and lengths
cached, a failed check for `k ≤ 32` always falls back to primary
postings, even if an earlier range has already filled the heap.

On other snapshots, or for `k > 32`, the collector can also use a
full heap from earlier ID ranges. If the boosted score at the cutoff
cannot beat the heap's last score, every omitted row loses, including
ties by ID. For example, on a 100-hit request the first range can fill
the heap from primary postings and the next range can use its summary.
If neither test proves the page complete, the collector reads the
primary list before offering any candidates from that range. Complete
groups can simply skip hidden rows.
Candidates arrive out of ID order, so compare the complete
`(score descending, range, row)` key against the heap root.

Single-term queries can use summaries on ordered base segments after
edits. The count uses the live document frequency even when BM25 uses
physical statistics. Overlapping edits compete with the surviving base
hits by score and document ID. Missing sections and unsupported cases
use the ordinary collectors.

## Storage and integration

- `append_impacts` runs after `encode_flat`, before sealing the segment.
  It considers up to 32 common ordinals with DF at least 4,096 and at
  least 1/16 of the segment. Skip a term if any frequency exceeds 64.
  Stop at the existing segment byte budget. The return value sets
  `Metadata.impacts` and the required `0x08000000` segment and manifest
  guard alongside `FLAT_FORMAT`. Legacy directories have no trailer.
- The extension ends the directory. All integers are little-endian.
  Each entry is `(term u32, payload bytes u32, payload CRC32 u32, payload)`.
  A final u32 gives the combined size of all entries excluding itself.
  A payload contains increasing `(frequency u32, full group size u32)`
  groups, each followed by `min(group size, 32)` packed u64 keys
  `(length << 32) | row`. The enclosing frame CRC covers the directory.
- `read_impacts` takes the full directory slice starting at file byte 12,
  populates `FlatDirectory.impacts` with absolute mapped offsets, and
  returns the prefix length for either [flat directory decoder](../storage/flat.md).
  Opening checks ordinals against the decoded word count.
- A row can belong to only one frequency group. The reader tracks the
  first 65,536 row ordinals with a bitmap and larger ordinals with a set.
- Within a group the collector scores each distinct length once. It can
  stop when the score drops below the threshold or ties a hit from an
  earlier range. A tie within the current range still needs the ID check.
  `verify_impacts` rebuilds every stored list from the primary postings
  and lengths and requires byte equality, even if both checksums were
  recomputed.

## Reusing a validated summary

On an immutable paged map, the reader packs two values into one atomic
eight-byte slot per summary (at most 256 bytes per segment):

- The low eight bits hold the capacity: the smallest number of visible
  retained rows across truncated groups, or 32 if no group is truncated.
  A nonzero capacity also records that the reader checked the keys.
- The upper bits hold the term's exact live document frequency after
  successful primary validation. Zero means no reusable count. A search
  that relies solely on the summary can record capacity alone.

Changing a segment's visibility mask clears both values. Capacity
alone never establishes a deep cutoff. Each use of the summary checks
its CRC. Each request tests the cutoff with the current weights and
boost and, where needed, the heap from earlier ranges.

With direct ID lookup and all segments fully live with cached lengths,
`search` and `top_k` can answer from the summary alone for `k ≤ 32`.
Otherwise they check the primary CRC even on a summary hit. The
[frequency pass](../../tallyho/index/ordered_visibility.blood) checks the CRC
before consulting live counts or prior position checks. Ranking can
reuse that check within the same query.

[`search_parallel` and `top_k_parallel`](execution.md#parallel-counted-or)
keep these rules. On all-live ranges, counted workers can validate
positions on first use. Top-only workers can only repeat the CRC after
position validation: a deep fallback can prune blocks without reading
their positions. Partially live ranges still need live counts.

Use `search_cached_impacts` (with total) and `top_k_cached_impacts`
(hits only) only if mapped files remain immutable. For an eligible
unfiltered single term, a validated count lets the reader skip the
primary CRC when the summary answers the query, including on edited
snapshots and deeper pages. If the cutoff fails, opening the primary
cursor checks its CRC. A query that reuses the summary's count still
checks the summary CRC on that fallback, even before the heap fills.
Damage to unused primary bytes can go undetected until primary access
or `verify`.

See [deep page timings](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-015.md#deep-pages)
and the [earlier timings after edits](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-014.md#final-comparison).
The [impact tests](../../tallyho/postings/impact_tests.blood) and
[deep page tests](../../tallyho/search/ordered_hints_tests.blood) cover cross-segment
cutoffs, norm collisions, overflow, hidden rows and damaged lists.
