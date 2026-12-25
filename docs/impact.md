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
to one token above it, ruling out ties with longer omitted rows. If
either test fails, use the normal posting list before offering any
candidates. This covers norm collisions, subnormal boosts and other
rounded ties. The test is conservative even when the adjacent length
never occurs.

Thus for `offset + limit <= 32`, every omitted row has at least that
many rows ahead of it. Candidates arrive out of ID order, so compare
the complete `(score descending, range, row)` key against the heap root.
Only the ordered all-live single-term path uses the summary. Its exact
match count is the sum of segment document frequencies. Missing sections,
larger pages, and unsupported cases retain the ordinary collectors.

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
  returns the prefix length for either [flat directory decoder](flat.md).
  Opening checks ordinals against the decoded word count.
- `impact_search` runs before `score_cursor` so a successful lookup reads
  and checksums just the secondary list. Damage confined to the unused
  primary list is detected on primary access or by `verify`. A row can
  belong to only one frequency group. The reader tracks the first 65,536
  row ordinals with a bitmap and larger ordinals with a set.
  `verify_impacts` rebuilds every stored list from the primary postings
  and lengths and requires byte equality, even if both checksums were
  recomputed.

See the [two-million-document comparison](benchmarks/scale.md) for
warm timings with both collectors, and the [regression tests](../tallyho/impact_tests.blood)
for cross-segment cutoffs, norm collisions, overflow and damaged lists.
