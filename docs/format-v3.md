# Manifest and segment formats

`CURRENT` describes the snapshot. A segment contains a directory,
posting lists, stored records and a term transducer. A `seg-<id>.th`
file can contain one segment or a [pack](#inline-frames-and-packs).
Some recent segments can live entirely in `CURRENT`. Search and
[fast JSON reads](json-fast.md) can use directory data without fetching
stored records.

## Compatibility

The [manifest writer](../tallyho/storage.blood) and
[segment writer](../tallyho/directory.blood) choose versions separately.
Use the highest applicable base version in each column:

| Feature | `CURRENT` | New segments |
| --- | --- | --- |
| Base index | 3 | 3 |
| Explicit default tokenizer | 4 | 4 |
| Typed schema, including repeated keywords or facets | 5 | 3 or 4 |
| Repeated numeric, IP or byte field | 6 | 3 or 4 |
| [Repeated text](repeated-text.md) | 7 | 7 if indexed, otherwise 3 or 4 |
| Field analyzer, default `raw` that emits empty strings, compounds, shingles, ordered filters or phrase aliases | 8 | 8 |
| Explicit `stored`, `fast` or [text options](text-options.md), or a `FacetEscaped` or `IpMapped` field | 9 | 9 |
| Any [registered JSON field](typed-json-design.md) | 10 | 10 |
| Any `Json` field with `fast: true` | 11 | 11 |

The [frame version](../tallyho/analysis_format.blood) is the base ORed
with the applicable extension bits:

| Bit | `CURRENT` bases | Segment bases | Meaning |
| --- | --- | --- | --- |
| `FILTER_FORMAT` (`0x100`) | 8–11 | 8–11 | [Compounds or shingles](filter-tokens.md) on any analyzer |
| `RECORD_FORMAT` (`0x200`) | 3–11 | 3, 4, 7–11 | Downgrade guard in `CURRENT`; at least one [record block](record-blocks.md) in a segment |
| `TEXT_OPTIONS_FORMAT` (`0x400`) | 9–11 | 9–11 | Explicit `index_option` or `fieldnorms`, including defaults |
| `FACET_FORMAT` (`0x800`) | 9–11 | 9–11 | At least one [escaped facet](facet-collector.md#literal-components) declaration |
| `CHAIN_FORMAT` (`0x1000`) | 8–11 | 8–11 | [Ordered token filters or phrase aliases](ordered-filters.md) on any analyzer |
| `JSON_PATH_FORMAT` (`0x2000`) | 10–11 | 10–11 | Downgrade guard in `CURRENT`; [path dictionary](#json-path-dictionary) in a segment |
| `GREEDY_FORMAT` (`0x4000`) | 8–11 | 8–11 | [Greedy compound splitting](filter-tokens.md#choosing-a-compound-rule); requires `0x100` |
| `IP_MAPPED_FORMAT` (`0x10000`) | 9–11 | 9–11 | A field uses [mapped IP keys](ip-compatibility.md) |
| `JSON_OPTIONS_FORMAT` (`0x20000`) | 10–11 | 10–11 | Explicit [dot or date options](json-compatibility.md), including false |
| `TAIL_FORMAT` (`0x40000`) | 3–11 | None | [Inline frames and packs](#inline-frames-and-packs), whole-manifest BLAKE3 |
| `TAIL_ZLIB_FORMAT` (`0x80000`) | 3–11 | None | Compressed inline frames; requires `TAIL_FORMAT` |
| `FLAT_FORMAT` (`0x01000000`) | 3 | 3 | Downgrade guard in `CURRENT`; [ordered single-field directory](flat.md) in a segment |
| `PAGED_FORMAT` (`0x02000000`) | 3 | 3 | [Mapped lengths and paged metadata](flat.md#paged-directory); requires `FLAT_FORMAT` |
| `PACKED_FORMAT` (`0x04000000`) | 3 | 3 | [Packed multi-field directory](packed.md) |
| `IMPACT_FORMAT` (`0x08000000`) | 3 | 3 | [Secondary posting lists](impact.md); requires `FLAT_FORMAT` |
| `SPLIT_FORMAT` (`0x10000000`) | 3 | 3 | [Rectangular directory and tag stripes](packed.md#directory-and-tag-stripes); requires `PACKED_FORMAT` |
| `MAPPED_TABLE_FORMAT` (`0x20000000`) | 3 | 3 | [Directly readable rectangular core](packed.md#mapped-rectangular-core); requires `SPLIT_FORMAT` and `PACKED_FORMAT` |
| `PATTERN_FORMAT` (`0x40000000`) | 3 | 3 | [Position dictionaries](blocks.md#position-dictionaries) in long posting lists; requires `PACKED_FORMAT` |

For example, `0x308` combines `FILTER_FORMAT` and `RECORD_FORMAT` on base 8.
Bases 5 and 6 are manifest-only. Unknown bits, unknown bases and
disallowed combinations return `Unsupported`. On a supported version,
inconsistent analyzer declarations or malformed metadata return `Corrupt`.

The manifest guards for record blocks, JSON paths, position dictionaries and alternate
directories protect against older writers that read only `CURRENT` before
appending. The guards live in the frame version. [Publication](../tallyho/transaction.blood)
adds the bits for every new segment and retains the old bits if any old
segment survives. A partial merge can therefore leave a guard set after
the last use of that encoding. A full rewrite derives the guards from
the output, which may use the same encodings again. See
[downgrading](record-blocks.md#downgrading) before using an older writer.

Formats 9–11 mirror the entire field layout in each segment, including
delete-only segments. Declarations select the version even when no row
supplies a value. A fast numeric field alongside ordinary JSON still
selects 10. Enabling fast access on one JSON field selects 11 without
granting fast access to the others. A mismatched layout or JSON version
gives `Error.Corrupt`. Reindex to change capabilities.

Readers also accept legacy segments 1 and 2 with compatible analysis.
Version 1 requires default analysis. Indexed repeated numbers require at
least version 3. Appends leave old segments intact. Compaction rewrites
selected live rows in the current format for the schema and analyzer.

## Framing

Each segment or manifest starts with four magic bytes (`THSG` for segments, `THCM` for
manifests), a little-endian u32 version and a little-endian u32 header
length. Except for manifests with `TAIL_FORMAT`, the header and data
precede a four-byte CRC-32 footer. From
version 2 onward the CRC covers the first 12 bytes and the header.
Version 1 also covers the data. A segment may occupy up to 256 MiB.
Keep the directory trusted: checksums detect accidental damage.

The JSON header of `CURRENT` plus 16 bytes of framing must fit in
1 MiB. Without `TAIL_FORMAT` there is no data section. Current manifests
list strictly increasing positive segment IDs
oldest first, the application payload and analyzer, plus the schema for
typed indexes. The last ID is the generation, or zero for an empty list.

### Inline frames and packs

Since 0.11, the [writer](../tallyho/inline.blood) sets `TAIL_FORMAT` exactly
when the manifest embeds frames or references a pack. The JSON is
unchanged. After it come the following fields, with all integers
little-endian:

1. Three u32s: pack count, first inline position and inline frame count.
   Positions are zero-based offsets into the JSON list of segment IDs.
   If there are no inline frames, the last two fields must both be zero.
2. One 40-byte descriptor per pack: first position (u32), visible count
   (u32), then the 32-byte digest stored at the end of that pack.
3. The inline frames. Each is a u32 byte length followed by a complete
   `THSG` frame in segment format 3 or later, at most 32 KiB including
   its original CRC. Together with the length prefixes, these frames
   occupy at most 192 KiB before compression.
4. A 32-byte BLAKE3 digest of everything from `THCM` through the last
   preceding byte, replacing the four-byte CRC.

With `TAIL_ZLIB_FORMAT` (0.12), item 3 is a little-endian u32 expanded
length followed by one complete [zlib stream](https://www.rfc-editor.org/rfc/rfc1950).
The stream expands to exactly the length-prefixed frames above. It must
end at the outer digest, use at most 256 DEFLATE blocks and save space
including the length word. The writer tries level 1 for runs of at least
two frames and keeps the raw form if the result would be as large or
larger. The reader checks the outer digest over the stored bytes, bounds
the expansion by the frame count and 192 KiB, then checks the frames.
Single frames, descriptors and packs always use their original layout.

Each range covers 1–24 consecutive IDs. Ranges are ordered and disjoint.
Packs precede the inline range. Standalone files can precede, separate or
follow ranges, so the inline run need not end at the current generation.
The [reader](../tallyho/inline_reader.blood) resolves any uncovered ID
to its own `seg-<id>.th`. The limit of 26,213 descriptors leaves room
for the three initial counts and the longer digest in a separate 1 MiB
allowance. `CURRENT` can occupy at most 2,240 KiB in total.

A pack is an immutable `seg-<first ID>.th` file: `THPK`, physical frame
count (u32), first segment ID (u64), the same length-prefixed frames
as above and a 32-byte BLAKE3 digest covering all preceding bytes.
The maximum length is 192 KiB plus 48 bytes. Each pack holds 1–24
physical frames. The visible count cannot exceed the physical count.
A suffix merge can shorten the visible prefix while retaining the whole
file and its original digest. The reader checks the digest against both
the file and `CURRENT`. It validates each frame boundary and embedded
generation. Only the visible frames become segments. Checksums do not
authenticate an untrusted index.

## Metadata

Use the [ordered directory layout](flat.md#reading-and-writing) for a
segment with `FLAT_FORMAT`. Its only valid extra bits are `PAGED_FORMAT`
and `IMPACT_FORMAT`, independently. A segment with `PACKED_FORMAT` uses
the [packed directory](packed.md#wire-format-and-compatibility) and
can also set `SPLIT_FORMAT`, `MAPPED_TABLE_FORMAT`, `PATTERN_FORMAT`
and `RECORD_FORMAT`.
Other segments use
the general layout below. A single manifest can cover all three. See
[compatibility and upgrades](compatibility.md) before changing versions.

Fixed fields are little-endian. Strings are UTF-8 prefixed by their byte
length. Use canonical unsigned base-128 varints for variable integers and
lengths, with zigzag for signed numeric values. Reject invalid UTF-8,
overlong varints, truncated values, trailing bytes and unbounded expansion.

| Byte | Field |
| ---: | --- |
| 0 | Segment generation, u64 |
| 8 | Start of stored records relative to data, u32 |
| 12 | Transducer size in bytes, u32 |
| 16 | Transducer CRC, u32 |
| 20 | Row count, u32 |
| 24 | Term count, u32 |
| 28 | Delete count, u32 |

A fixed-width generation lets the writer encode metadata and check the
full size before taking the publication lock. The variable area follows:

1. Rows, in insertion order. Each starts with the ID string,
   an optional [block descriptor](record-blocks.md#directory-and-data),
   `(length << 1) | gzip` and u32 record CRC. Then come three counted
   sequences: field and signed token count, field and tag string, field
   and signed number. Field names are strings.
2. Terms, ordered by field and word: field string, word string, length,
   document frequency and u32 list CRC. The sum of lengths must equal the
   recorded start of stored records.
3. Deleted ID strings.
4. Analyzer language, synonym count, then pairs of source and target strings.
5. Tokenizer and layout: format 3 ends after the synonyms. Format 4 packs
   a `Tokenizer`; 7 packs an optional tokenizer. Formats 8–11 pack an
   optional tokenizer, a repeated-text flag and field analyzer declarations.
   The declaration count (at most 1,024) precedes unchanged tuples of
   field name, language, synonyms and optional tokenizer. Names must be
   valid, unique and at most 1,024 bytes. With `0x100`, append one
   [filter record](../tallyho/analysis_format.blood) for the default,
   then one per tuple in order, including unfiltered analyzers. Each
   record packs a count (0–1,024), that many nonempty dictionary strings
   (up to 256 bytes each) and a width (0 for off, otherwise 2–4).
   With `0x1000`, append one [chain record](../tallyho/chain_format.blood)
   for each analyzer in the same order, after all `0x100` records if present.
   Each chain begins with a count (0–16) of ordered filters. Tags 0, 1
   and 2 mean lowercase, ASCII folding and alphanumeric-only. Tag 3 carries
   an unsigned byte limit, 4 a counted list of stopwords and 5 a stemmer
   name. An analyzer may contain up to 1,024 literal stopwords of at most
   256 bytes each. A count (0–256) of phrase aliases follows. Each has
   2–8 counted input strings and one output string, all nonempty and at
   most 256 bytes each. The declarations preserve the original spellings.
   With `0x4000`, append one Boolean per analyzer after the filter and
   optional chain records. The default comes first, then the field
   declarations in order. A `1` enables greedy splitting with literal
   dictionary entries; `0` keeps the default rule. At least one flag must
   be `1`. The manifest derives this bit from analyzer declarations even
   when no row uses the analyzer.
   Formats 9–11 then pack the [field layout](../tallyho/capabilities.blood),
   preserving explicit flags separately from omissions. With `0x400`,
   [indexed text flags](../tallyho/text_options.blood) use bits 9–10 for
   `index_option` (0 omitted, 1 basic, 2 freq, 3 position) and bits 11–12
   for `fieldnorms` (0 omitted, 1 false, 2 true). Bits 0–8 are unchanged.
   The frame bit must agree with the presence of these declarations.
   `0x800` must agree with the presence of `FacetEscaped` in the manifest
   schema and each segment's field layout. It adds no payload. Encoded
   tag keys use `%25` and `%2F` for literal percent and slash. The guard
   also applies to delete-only segments.
   `0x10000` records the presence of `IpMapped` in the layout. With
   `0x20000`, JSON fields use bits 13–14 for `expand_dots` and bits
   15–16 for `infer_dates` (0 omitted, 1 false, 2 true).
6. From format 4, each row has one unsigned position extent per text field.
   The extent is zero for no tokens or the greatest token start plus its
   field's shingle width (one without shingles). Configured analysis allows
   262,144 tokens and 262,144 positions plus one separator per additional
   value. A nonempty shingled field needs at least count + width − 1
   positions. Positional postings store starts; the full span must
   fit the extent. Reduced lists keep the same row extents.
   When repeated text is enabled, each row's value order follows its extents.
7. Formats 10 and 11 append the optional [path dictionary](#json-path-dictionary),
   then a packed vector of
   [JSON projections](../tallyho/json_projection.blood) per row, prefixed
   by its byte length as a varint. Rows without projected JSON have an
   empty vector.

Each present indexed or fast JSON field appears in schema order with its
name, positive root count and sorted path groups. `{}` adds one root
without adding a group. A group records the encoded path, a null flag,
four scalar key sequences (signed, unsigned, floating-point and Boolean)
and decoded strings with source ordinals, position extents and tokens.
Bit 0 of the flag byte marks null. Bit 1 marks a nonempty vector of
signed millisecond keys following the strings, allowed only with date
inference enabled.
Fast-only strings have zero extent and no tokens. Indexed and fast access
share one projection when both are enabled. Stored-only JSON has no entry.

## JSON path dictionary

Without `0x2000`, every group carries its length-prefixed path. With the
bit set, the segment stores a varint count followed by that many distinct
length-prefixed paths. Each group replaces its path with a zero-based
varint ID. All other fields keep their inline encodings. IDs follow first
use across rows, fields and groups. Groups within each field still sort
by encoded path. IDs have no meaning outside their segment.

The [writer](../tallyho/json_path_table.blood) considers segments with
at least eight rows. It falls back to inline paths if the table exceeds
16,384 entries or 1 MiB of length-prefixed strings, or if replacing paths
would save less than 64 bytes after allowing for the table and a three-byte
count. It ignores any additional savings from shorter row lengths. Each ID
fits in one or two bytes. A snapshot can contain both encodings.

Open rejects an empty table, duplicate paths, out-of-range IDs, gaps in
first-use order, unused entries and a dictionary segment without the
manifest guard. Each encoded path is limited to 1,024 bytes. Open checks
parent groups and key encoding and charges each reference at its full
inline size before expanding it. The packed projections may expand to at
most 16 MiB per row and 256 MiB minus the 16 framing bytes in aggregate.
The physical file limit still applies. Source replay compares expanded
paths, so remapping an ID to another valid path cannot pass `verify`.
See the [storage measurements](json-study.md#path-dictionary-results).

## Data

Concatenate [posting lists](blocks.md), stored records and the [FST](fst.md).
[Paged segments](flat.md#paged-directory) put metadata pages between
the records and FST and group the densest posting lists at the start.
Flat segments can also use [word-coded records](flat.md#stored-text)
with marker 3. Other layouts follow these rules:
Derive individual offsets by accumulating lengths after checking against
the section sizes. Through format 8 a record starts with byte 1 followed
by one string per text occurrence. Formats 9–11 use byte 2 and omit text
already available from shared fast tags. The final string holds the
application data or a typed envelope. With `retain_source` the envelope
contains the full typed document. Without it, formats 9–11 keep the
application string, stored-only fields and every original JSON object,
even when `stored: false`.

Reconstruct ID, field names, tags and numbers from the row. For standalone
records, check the CRC of the ID bytes followed by the on-disk record
before decoding. Gzip is optional per standalone record and decompression
is bounded by the document limit. [Record blocks](record-blocks.md) add
a checksum over shared compressed bytes and bind each ID to its
uncompressed record.

## Verification

Open checks the frame, directory layout, generation, analyzer and FST CRC.
Paged readers also check the posting permutation with the FST. They
validate metadata pages on demand. Mapped rectangular readers check term
checkpoints at open and decode groups of up to 16 terms on access.
A projected reader can skip inflation of omitted tag blocks in a rectangular segment.
Typed snapshots also check indexed fields against the schema. Posting
lists and records have separate checksums, checked on access. In a
standalone segment, damage to one stored record can leave searches and
other records usable. In an inline frame or pack, the enclosing digest
also covers the stored bytes. Damage anywhere in that range, including
a hidden pack suffix, can prevent the entire index from opening.

`verify(index)` scans the pinned snapshot. Use a fresh open or
`th verify INDEX` to check the current files: a reader's copies of
inline frames and packed frames cannot reflect later damage on disk.
Open checks the framing and digest of a hidden pack suffix, but the
suffix is outside the snapshot and receives no record-level checks.

For each segment in the snapshot, `verify` validates the FST against the
term directory, decodes all posting lists and reads every stored record. It
checks deferred metadata pages, term groups and tag blocks and reconstructs any
[impact lists](impact.md) from their primary postings. It
checks retained typed source against the indexed fields. From format 4
it also reanalyzes text and compares token counts and position extents.
It does not rebuild every posting from source.

For formats 10 and 11, open checks [JSON structure](../tallyho/json_directory.blood),
including required projected roots and the absence of tokens on fast-only
strings. `get`, `get_typed` and live merges [replay](../tallyho/json_index.blood)
each selected row from source. `verify` replays every row, including
superseded ones. Replay uses the pinned analyzers for indexed strings
and compares the packed projection byte for byte. A mismatch gives
`Error.Corrupt`.
