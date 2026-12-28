# Ordered single-field segments

A disk writer can use a compact directory when a chunk has at least 4,096
documents, no deletes, no typed schema, the default analyzer and one identical
text field name of at most 23 bytes. Each document may also have an opaque
stored string. Tags and numbers rule out this layout. IDs must be
strictly increasing, ASCII and a fixed width of 1–256 bytes.

## Reading and writing

The segment and `CURRENT` set bit `0x01000000` on layout 3. Older readers
reject the required extension. A transaction can mix general and compact
segments. The manifest keeps this guard across incremental updates; a full
rewrite recomputes it. `compact` preserves increasing ID order for disjoint
ranges. Eligibility is checked again for each output chunk.

For an index that starts with disjoint flat ranges in increasing ID order,
an update need only store the newer live IDs in a hash map. On open, each
newer ID or deletion masks the matching base row. Point reads consult the
map first, then the still-visible base rows. A full rewrite with up to
262,144 live edits sorts their map slots and merges them into the ordered
stream. Larger edits use the ordinary segment traversal. A suffix merge
still preserves deletes needed to hide older documents.

During an ordered rewrite, the [compactor](../../tallyho/writer/compaction.blood)
can use stored word codes directly when each spelling is already one
normalized token. It checks the stored record just as a point read does,
reconstructs postings and positions from the codes, then translates
ordinals into the output dictionary. It does not trust or copy the old
postings. Escapes, nonidentity spellings and plain or gzip records go
through the ordinary decoder. A chunk that no longer qualifies for flat
storage uses the general builder. The output follows the same format
and size limits as a fresh build.

The directory uses little-endian integers. Its first 32 bytes contain the
generation (u64), the end of the postings, the FST length and CRC32, the row
and word counts (five u32s), the ID layout and the number of common codes
(two u16s). The field name follows as a length-prefixed UTF-8 string.
The first two variable sections are common to both flat layouts:

1. Up to 127 common u16 ordinals. Select from the first 32,768 terms by
   descending document frequency, then by ascending ordinal.
2. The low nine bits of the ID layout give the byte width. With the high
   bits zero, concatenate every ID. Otherwise the high bits give the width
   of a consecutive decimal suffix (1–18 digits, ID width at most 23).
   Store the first ID only. The reader checks that the last number fits
   without carrying into the prefix. Gaps require literal IDs.

Without `PAGED_FORMAT`, the directory continues with:

1. Three u32s per row: exclusive record end shifted left one bit with a
   gzip flag in the low bit, CRC32 over ID and record bytes, token count.
2. Four u32s per term: exclusive posting end, document frequency, CRC32
   of the posting list and exclusive word end within the vocabulary.
3. The concatenated UTF-8 vocabulary. All word ends must lie on character
   boundaries and words must be strictly increasing in byte order.

Posting and record ends are offsets into the data region after the directory.
The reader checks boundaries, order, counts, code selection and the FST
checksum when opening. It keeps lengths contiguous, reads term offsets from
the mapping and checks posting and record checksums on access. `verify`
also rebuilds the canonical FST and reads every posting list and record.

### Paged directory

For at least 8,192 rows with at most 255 tokens each, the writer sets
`PAGED_FORMAT` (`0x02000000`) alongside `FLAT_FORMAT`. The reader uses
the exact length bytes directly in the mapping. It allocates a visibility
mask for an ordered range only when a later segment hides a row.
The reader also packs hidden rows into 64-bit words. An append refresh
sets the newly hidden bits. This lets [live-frequency scans](../search/execution.md#competitive-eligibility)
and column filters skip work on unaffected rows.

The [paged header](../../tallyho/storage/pages.blood) follows the common codes and
IDs. It contains, in order:

1. A u32 byte count for the metadata stored after the records, then one
   unsigned length byte per row. The reader sums these for field statistics.
2. One u32 CRC32 for every 512-byte page of that metadata. The last page
   can be shorter.
3. A u32 count followed by the increasing u32 ordinals of terms present
   in at least half the rows. There can be at most 510. The CRC at header
   byte 16 covers the FST followed by this count and these ordinals.
   The reader checks it at open, so a change to the permutation cannot
   silently redirect a list after the enclosing frame CRC is repaired.
4. A u32 count and up to 1,024 copies of frequently used descriptors
   in lexical order. Each stores the ordinal, posting offset, length,
   document frequency and posting CRC32 as five u32s. Candidates occur
   in at least 1/256 of the segment's documents. Duplicating these small
   entries avoids reading unrelated metadata pages for frequent terms.

The data region holds postings, records, paged metadata, then the FST.
Lists present in at least half the rows come first to reduce the number
of pages touched by a dense union. Both groups retain lexical order.
The FST and word codes always use lexical ordinals.

The paged metadata holds two u32s per record (flagged end and CRC32),
one u32 word end per lexical ordinal, three u32s per **physical** list
(posting end, document frequency and CRC32), and the UTF-8 vocabulary.
An access checks the relevant metadata pages, including the preceding
end offset where required. `verify` checks all pages, compares the
duplicate descriptors, checks vocabulary and code ordering, rebuilds
the FST and validates the data. A successful open alone gives no such
guarantee.

Either flat layout can end its header with [impact lists](../search/impact.md)
under `IMPACT_FORMAT` (`0x08000000`). The full header, including these
lists, is covered by the frame CRC32. Keep all required bits in `CURRENT`.

### Linux read-ahead

When pinning a snapshot with the paged format flag, the reader asks
Linux to prefetch the first 96 KiB and last 4 KiB of each standalone
segment file. For files up to 100 KiB it requests the whole file in
one call. If more than 256 files need pinning, the reader starts with
the newest. Snapshots with [inline frames or packs](format.md#inline-frames-and-packs)
use manifest order throughout. The reader copies those small frames
into memory and spends the read-ahead budget only on standalone files.

The reader has a budget of 512 units across all layouts in that snapshot.
Files up to 50 KiB cost one unit each; larger files cost two even if
they need only one call. This covers 256 large segments or a mix such
as the 200 large segments and 100 small updates in the
[10M benchmark](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/cold-09.md). Requests total at most 25 MiB
and 512 calls. Actual I/O depends on the filesystem.

After checking the header and FST, the reader requests random access
for paged mappings of at least 1 MiB. This reduces the extra pages read
for a short list in each segment. Reading a record, verifying the segment
or opening a list of at least 64 KiB restores normal read-ahead for that
mapping. Dictionary expansions do the same if they cover at least 256
terms and a quarter of the dictionary. Explicit `term_set` lookups
check each word separately.

While the random hint is active, a text range on the mapped field can
trigger an early switch. If the dictionary has at least 256 terms, the
reader uses the FST to estimate the insertion rank of each supplied
bound, even one absent from the vocabulary. Each probe examines at
most 1,024 arcs. A failed estimate only skips the early hint. The
ordinary dictionary search determines the interval and checks the pages.
These hints are local to the mapping, best effort and independent of the
file format. See the [cold-query measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/cold-09.md).

### Stored text

A record beginning with byte `3` holds the original text byte count,
contiguous word codes, then the ordinary length-prefixed stored string.
Decode until the text reaches its original byte count, inserting one ASCII
space between decoded words. Codes 0–126 select common words. A high bit introduces a
two-byte big-endian ordinal with that bit removed. Code 127 escapes one
length-prefixed literal, including an empty literal for repeated or trailing
spaces. Only exact surface strings use the dictionary. This preserves
case, punctuation, non-ASCII text and whitespace. The writer also supports
ordinary standalone records and compares larger payloads with gzip.

## Search

For disjoint ordered ID ranges, a named single-field term or disjunction
can rank `(range, row)` pairs and materialize the IDs on the final page.
Field length and frequency select reusable BM25 factors. A bitmap tracks
the touched rows in each 4,096-row window, including rows with score zero.
Top-k can skip windows with a losing upper bound. Highly skewed list sizes
use [MaxScore](../search/execution.md#block-max-maxscore) with the same resolved
lists and weights. Exact counts still include losing rows. Updates can
reuse this ordered base and [merge winners](../../tallyho/writer/ordered_merge.blood)
with newer rows by score and stable ID. A tie across segments can require
temporary numbered IDs. The heap retains row addresses even for a deep
offset, and only the returned hits keep owned IDs.

For a constant-score union such as a fuzzy prefix, the
[bitmap collector](../../tallyho/search/term_union.blood) can mark rows directly
from paged postings. It handles full frames of 128 single occurrences
with gap widths below eight bits and one-byte positions. It checks row
and position bounds, the canonical width and padding. Other frames use
the general decoder. Filters and deletions still apply to the union.

For one frequent term on ordered ranges, a page ending at
rank 32 or earlier may only need the [shortest rows per frequency](../search/impact.md).
After edits, the collector excludes hidden rows and checks that enough
survivors remain in each frequency group. It computes exact BM25 for the
requested statistics, verifies that rounding cannot change the cutoff
and falls back to the full postings when necessary.

Two distinct terms at fixed phrase positions use an ordered intersection.
Short position lists can be matched with shifted bit sets. Other cases
retain explicit positions, including repeated terms and slop. The scoring
and membership tests compare disk results with the general in-memory path.
