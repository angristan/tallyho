# Segment formats 3 and 4

The row directory holds IDs, field lengths, tags and numbers. Search can
use these and the term dictionary without decoding stored text. Fetching
a document reads its text and application string from one stored record.

## Compatibility

`CURRENT` and `seg-<id>.th` have separate version numbers. Current writers
choose the segment format from the analyzer and the manifest version from
the following rules:

| Index | `CURRENT` | Segments written |
| --- | --- | --- |
| Schemaless, no explicit tokenizer | 3 | 3 |
| Schemaless, explicit tokenizer | 4 | 4 |
| Typed, all fields single-valued or only `Keyword` and `Facet` allowed to repeat | 5 | 3 or 4 |
| Typed, any `I64`, `U64`, `F64`, `Bool`, `Date`, `Ip` or `Bytes` allowed to repeat | 6 | 3 or 4 |

For either typed version, an explicit tokenizer selects format 4.
The declaration alone selects version 6, even for a stored-only field
or an empty index. Both segment formats already store counted sequences.
A missing schema or a schema that disagrees with version 5 or 6 is corrupt.

Readers also accept legacy segments 1 and 2 with compatible analysis.
Version 1 requires the default analysis. An explicit tokenizer requires
version 4 throughout, and indexed repeated numbers require at least
version 3. Appends leave old segments intact. Compaction rewrites the
selected live rows in the current format for the analyzer.

## Framing

Each file starts with four magic bytes (`THSG` for segments, `THCM` for
manifests), a little-endian u32 version and a little-endian u32 header
length. The header and data precede a four-byte CRC-32 footer. From
version 2 onward the CRC covers the first 12 bytes and the header.
Version 1 also covers the data. A segment may occupy up to 256 MiB.
Keep the directory trusted: checksums detect accidental damage.

`CURRENT` has a JSON header and no data section. Its 1 MiB limit includes
framing. Current manifests list strictly increasing positive segment IDs
oldest first, the application payload and analyzer, plus the schema for
typed indexes. The last ID is the generation, or zero for an empty list.

## Metadata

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
   `(length << 1) | gzip` and u32 record CRC. Then come three counted
   sequences: field and signed token count, field and tag string, field
   and signed number. Field names are strings.
2. Terms, ordered by field and word: field string, word string, length,
   document frequency and u32 list CRC. The sum of lengths must equal the
   recorded start of stored records.
3. Deleted ID strings.
4. Analyzer language, synonym count, then pairs of source and target strings.
5. Format 4 only: the packed `Tokenizer` configuration, then one unsigned
   position extent per text field in row order. The extent is zero for no
   tokens or the last token position plus one. It can differ from the
   token count. Both are limited to 262,144.

## Data

Concatenate [posting lists](blocks.md), stored records and the [FST](fst.md).
Derive individual offsets by accumulating lengths after checking against
the section sizes. A stored record starts with byte 1, followed by one
string per text field in row order, then the application's stored string.
Reconstruct ID, field names, tags and numbers from the row. Check the CRC
of the ID bytes followed by the on-disk record before decoding. Gzip is
optional per record and decompression is bounded by the document limit.

## Verification

Open checks the frame, directory layout, generation, analyzer and FST CRC.
Typed snapshots also check indexed fields against the schema. Posting
lists and records have separate checksums, checked on access. Damage to
one stored record can leave searches and other records usable.

`verify(index)` (CLI: `th verify INDEX`) validates the FST against the term
directory, decodes all posting lists and reads every stored record. It
checks retained typed source against the indexed fields. For format 4 it
also reanalyzes the text and compares token counts and position extents.
It does not rebuild every posting from source.
