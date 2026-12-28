# Term dictionaries and postings

Look up a field and term in the [transducer](#fielded-term-transducer)
to find its ordinal, then read the [posting blocks](#posting-blocks-from-version-2-onward)
for that term. The [segment format](format.md) determines how to locate
each byte range. [Format 1](#positional-postings-format-1) has a sorted
dictionary and a different list encoding.

## Fielded term transducer

The v2 transducer maps a field and a word to the word's zero-based index
in `Metadata.terms`. The builder requires strictly increasing `(field, word)`
pairs. Field names live in the metadata. An empty query field selects every
field, including any run whose name is empty.

### Wire format

The segment supplies the version, byte range and checksum. Empty dictionaries have a zero-length range. For nonempty dictionaries:

1. States appear in postorder. Each contains `2 * suffix_count + final`,
   the outgoing edge count, then pairs of Unicode scalar and target byte
   offset. All numbers use canonical unsigned LEB128. Offsets start at the
   first byte of the transducer. Labels strictly increase and targets precede
   their parent. `final` is 1 if the empty suffix is accepted, otherwise 0.
2. Each field has a directory entry of two little-endian u32 values: its
   first ordinal and its root offset. Entries follow field order. The next
   ordinal boundary is the next entry's first ordinal or `terms.len()`.
3. A little-endian u32 gives the directory entry count.

For each word the builder closes the suffix beyond its common prefix with
the next word in the same field. Children already have canonical offsets
when the builder interns a state by its encoded bytes. Equal suffix languages
therefore share one state, even across fields. Only the unfinished branches
stay on the construction stack.

### Lookup and integrity

A state's suffix count includes its final marker and the counts of all
children. Its first ordinal belongs to the final marker if present. To take
an edge, add that marker and the counts of earlier siblings to the current
ordinal. For example, `ax` and `bx` can share their `x` state: entering
through `b` adds one to the ordinal. A matched prefix returns the entire
half-open ordinal interval in one step.

Lookup reads the directory and walks selected roots directly in the byte
slice. At depth `d`, a one-edit match can consume `d-1`, `d` or `d+1`
query scalars. The walker tracks those possibilities, a zero-cost path and
an unfinished adjacent swap. It discards edges with no live continuation.
It saves a frame only when siblings remain, so a long unary path needs no
recursive calls. Each path into a shared state carries its own ordinal and
edit state. Results follow dictionary order.

The caller checks the range checksum. Lookup checks bounds, descending
offsets and rank budgets on visited paths. Full integrity verification uses
`validate_fst`: it rebuilds the canonical stream from metadata and compares
every byte, including skipped subtrees and the directory. This costs a build
and its temporary state table. Keep it off the per-query path.

## Posting blocks from version 2 onward

The dictionary supplies the physical document frequency, length and
CRC32 of each list. On mapped segments, `term_bytes` checks the whole
list CRC before a scan or seek. In-memory segments skip this CRC.
Version 3 introduced a compact alternative to the version 2 directory.
Both use the same [block payload](../../tallyho/postings/blocks.blood), including
in later segment formats. See [format 1](#positional-postings-format-1) for legacy lists.

### Posting detail

[Text options](../fields/text-options.md) select a mode for each field. The layouts
below describe the default positional lists. The list tag must match the
field mode or the reader returns `Error.Corrupt` on access.

| Mode | Compact first three bytes | Directory `df` bits 31–30 | After packed row gaps |
| --- | --- | --- | --- |
| `position` | `df 54 ff` | `00` | Frequency and last position pairs, then deltas |
| `freq` | `df 55 ff` | `01` | One positive unsigned varint frequency per row |
| `basic` | `df 56 ff` | `10` | Nothing; each row counts once |

Compact markers are hexadecimal. In the directory layout, the low 29
bits give the count. Bit 29 (`0x20000000`) permits
[position dictionaries](#position-dictionaries) only in positional lists
with `df > 128`. Both reduced modes set the position offset to the payload
end in every block. In compact lists both omit header item 5
below; `basic` also omits items 3 and 4 (maximum 1, total `df`).
For row 7 with one occurrence, the compact bytes are `01 55 ff 07 01 00 01`
for `freq` and `01 56 ff 07 00` for `basic`.

### Version 3 compact header

`encode_list` uses this layout for 1 to 128 postings when all row IDs and
positions fit in u32. Empty lists, longer lists and larger values use
`encode_blocks`, which still writes the version 2 format.

Start with three bytes: `df`, `0x54`, `0xff`. The first byte is the raw
posting count (so 128 is `0x80`). The marker in bytes 1 and 2 would put
a little-endian v2 count above the expansion limit. Readers can therefore
identify the layout without consulting the segment version.

The following fields are canonical unsigned varints, in order:

1. First row.
2. Last row minus first row, omitted when `df = 1`.
3. Maximum term frequency, omitted when `df = 1`.
4. Total occurrences. For one posting this also gives the maximum frequency.
5. Byte length from the width byte through the final frequency/position pair.

The single payload follows immediately. Add the final length to the payload
start to locate the position deltas. The dictionary length gives the end.
The reader caches the frame when opening the list, so a seek needs only
one comparison against the last row.

For row 7 with position 5, the entire list is `01 54 ff 07 01 03 00 01 05`
(9 bytes, versus 47 in v2). For consecutive rows 0 through 127 with one
position equal to each row ID, the list takes 267 bytes (301 in v2).

### Version 2 directory

All offsets are absolute byte offsets from the start of this list.
Fixed-width integers are little-endian.

1. A u32 document frequency `df` with the flags above. An empty list ends here.
2. One u64 final row per group of up to 16 blocks.
3. One 32-byte header per block of 128 postings. Only the final block can
   be short. Its length follows from `df`.
4. Block payloads in order, without padding between blocks.

| Header offset | Type | Meaning |
| ---: | --- | --- |
| 0 | u64 | First row, inclusive |
| 8 | u64 | Last row, inclusive |
| 16 | u32 | Largest term frequency in this block |
| 20 | u32 | Start of position deltas |
| 24 | u32 | End of payload, exclusive |
| 28 | u32 | Number of occurrences through this block, inclusive |

The first payload starts after the header table. Each subsequent payload
starts at the previous end.

### Shared block payload

The low seven bits of the first byte give the minimum bit width
needed for the block's `row[i] - row[i-1] - 1` values. Pack those values
least significant bit first, with zero padding to the next byte. Width
zero represents consecutive rows. Widths 1, 2, 4 and 8 use 16-lane SIMD
for complete groups. Other widths and tails use scalar extraction.

Ordinary positional blocks then store `(frequency, last position)` pairs
in row order as canonical unsigned varints. The remaining stream holds
`frequency - 1` unsigned varints per row: the first position and then
positive deltas. A singleton
needs no bytes in this stream. For example, `[0, 4, 9]` stores `(3, 9)`
and deltas `0, 4`.

When the pairs occupy exactly two bytes per posting, the reader checks
that each byte is below 128 and reads the values directly. With a gap
width of at most 16 and a final row that fits in `u32`, `short_counts`
can check the accumulated row at the end. Wider gaps or larger rows
require per-gap bounds checks. All paths check positive frequencies,
`frequency <= last_position + 1`, totals, row endpoints, minimum gap
width and the exact maximum frequency in the frame.

The index layer checks final positions against field token counts in
v2 and v3, using the [mapped length cache](../search/execution.md) when available.
From v4 onward, the frequency must fit the token count and the last
position must be below the field's separate position extent. Stopwords
and gaps between values can make that extent larger than the token count.

### Position dictionaries

In a [guarded packed segment](packed.md#wire-format-and-compatibility),
a flagged list can mix ordinary blocks and dictionary blocks. Bit 7 of
the width byte marks a dictionary block. The low seven bits give the
usual row gap width, at most 16. The block must contain 128 postings
with row IDs that fit in u32. After the packed gaps, read:

1. A one-byte entry count `k` (1–64). Each entry represents a complete
   sequence of positions, including any interior positions.
2. One pair per entry: frequency (u8, 1–32) and last position (u16,
   little-endian).
3. One zero-based code per row. For `k = 1` omit the codes. For 2–16
   entries pack two codes per byte, earlier row in the low nibble.
   For 17–64 entries use one byte per row.
4. At the header's position offset, read `frequency - 1` bytes per
   entry in dictionary order. Each byte is below 128. The first gives
   the absolute position and the rest are positive deltas. Every
   reconstructed position must precede the stored last position.

The [encoder](../../tallyho/postings/position_encoder.blood) tries each block
independently when `patterns` is enabled (default `false`). It keeps a
dictionary only if it saves at least 32 bytes against the minimum
ordinary size after the gaps (`128 + occurrences` bytes). Any miss,
including a short tail, leaves that block ordinary.

Even a count scan [checks](../../tallyho/postings/position_patterns.blood) dictionary
deltas, exact stream lengths, code bounds and first-use order. Every
entry must be used. The header maximum and occurrence total reflect
all 128 rows, counting repeated codes each time. Phrase cursors and full
decoders expand at most `128 * 31` delta bytes per dictionary block.

### Validation and limits

`block_bounds` checks the directory and, for flagged lists, reads the
width byte to identify the block layout. For a frame
with `n` postings, `t` occurrences and reported maximum frequency `m`,
the header must satisfy `1 <= m` and `m + n - 1 <= t <= m * n`.
[Competitive scoring](../search/execution.md) can use this maximum before decoding
the frame. Only decoding proves that the observed maximum equals `m`.

`skip_blocks` uses the compact frame or binary-searches group and block
endpoints for the first candidate in
`[start, end)`. It validates the counts of each visited block. `block_counts`
checks all counts, including the exact frequency maxima and row endpoints.
Both skip ordinary position deltas. Use `decode_blocks` for an
integrity check: it validates all streams before allocating posting vectors.
Partial reads assume a verified list and cannot detect inconsistent bytes
in streams they skip.

The encoded list and the estimated expanded list each have a 256 MiB
limit. Expansion charges 64 bytes per posting plus eight per occurrence,
as in v1. The writer measures both sizes before reserving output. Readers
bound `df` before computing table sizes and check cumulative occurrence
counts against the remaining expansion budget. Each posting needs at
least one occurrence, so a valid list has at most 3,728,270 postings
(`floor(33,554,432 / 9)`), even when the encoded bytes would allow more.

## Positional postings, format 1

This legacy format interleaves rows and positions. For v2 and later,
see [posting blocks](#posting-blocks-from-version-2-onward). Each dictionary span holds one list for
a `(field, term)` pair. Opening a v1 file checks the segment CRC including
the data area. The caller checks the list's physical document frequency
against the dictionary.

All integers except the bitmap width are minimal unsigned LEB128 `u64`s.
Each byte contributes seven low bits, least significant group first. Bit 7
signals another byte. A tenth byte must equal `01` hex.

```
list   = document_frequency block...
block  = first_row [width row_payload] occurrences...
occurrences = frequency first_position position_gap...
```

Split the list into blocks of 128 rows and one shorter block if needed.
The remaining document frequency determines each block's size `n`. An empty
list is `00`. Each block starts with an absolute zero-based row. A singleton
omits both width and row payload. For `n > 1`, read one raw width byte:

- **Zero:** read `n - 1` positive gaps from the preceding row.
- **Nonzero:** read that many bitmap bytes. Bit `b` of byte `i` represents
  row `first_row + 1 + 8*i + b`, with bit 0 least significant. Enumerate
  the `n - 1` set bits in ascending order.

Use the bitmap exactly when `ceil((last_row - first_row) / 8)` fits in a
byte and is strictly smaller than the sum of the encoded gap lengths.
Ties use gaps. The bitmap ends at the byte containing its highest set bit.
At 255 bytes it can span at most 2,040 rows beyond the first. This
on-disk choice is independent of the [query-time bitmap](../search/execution.md)
used to combine matches from several lists.

After the rows, read one occurrence record per row in order. The frequency
is positive. The first position is absolute and zero-based; the remaining
`frequency - 1` values are positive gaps from the preceding position.

For example, rows `0, 1, 8` with positions `[0, 128]`, `[5]`, `[0]` encode as:

```
03  00 01 81  02 00 80 01  01 05  01 00
df  rows      row 0        row 1  row 8
```

### Legacy validation and limits

Rows increase across block boundaries and stay below the segment row count.
The positional decoder checks the complete span before allocating output. It rejects
truncation, trailing bytes, nonminimal integers, alternate block encodings,
invalid counts, out-of-range rows and overflowing sums with `Error.Corrupt`.
It uses a 128-row scratch array and repeats the scan to construct the result.
The frequency-only path scans once, appending one triple per validated row
without reserving from an unverified count. Both paths check the final
position against the corresponding field length in the index layer.

Even a [direct ID visit](../results/collectors.md#count-or-visit-matching-ids) reads every position gap and builds
the full frequency vector before its first callback. The live mask
determines which rows can match. A single v1 segment sends the entire
snapshot through exhaustive execution for both `search` and `top_k`.

Both directions limit the encoded list to 256 MiB and require
`8 * document_frequency + sum(frequency) <= 33,554,432`. This charges 64 bytes
per posting plus 8 per position against a 256 MiB expansion budget. Actual
allocator overhead varies. The encoder reports `Error.Limit` for either cap
and `Error.Invalid` for invalid rows or positions. Since each posting
needs at least one position, the expansion limit allows at most
3,728,270 postings in one list.
