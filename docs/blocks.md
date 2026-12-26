# Posting blocks from version 2 onward

The dictionary supplies the physical document frequency, length and
CRC32 of each list. On mapped segments, `term_bytes` checks the whole
list CRC before a scan or seek. In-memory segments skip this CRC.
Version 3 introduced a compact alternative to the version 2 directory.
Both use the same [block payload](../tallyho/blocks.blood), including
in later segment formats. See [format 1](postings.md) for legacy lists.

## Posting detail

[Text options](text-options.md) select a mode for each field. The layouts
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

## Version 3 compact header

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

## Version 2 directory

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

## Shared block payload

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
v2 and v3, using the [mapped length cache](execution.md) when available.
From v4 onward, the frequency must fit the token count and the last
position must be below the field's separate position extent. Stopwords
and gaps between values can make that extent larger than the token count.

## Position dictionaries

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

The [encoder](../tallyho/position_encoder.blood) tries each block
independently when `patterns` is enabled (default `false`). It keeps a
dictionary only if it saves at least 32 bytes against the minimum
ordinary size after the gaps (`128 + occurrences` bytes). Any miss,
including a short tail, leaves that block ordinary.

Even a count scan [checks](../tallyho/position_patterns.blood) dictionary
deltas, exact stream lengths, code bounds and first-use order. Every
entry must be used. The header maximum and occurrence total reflect
all 128 rows, counting repeated codes each time. Phrase cursors and full
decoders expand at most `128 * 31` delta bytes per dictionary block.

## Validation and limits

`block_bounds` checks the directory and, for flagged lists, reads the
width byte to identify the block layout. For a frame
with `n` postings, `t` occurrences and reported maximum frequency `m`,
the header must satisfy `1 <= m` and `m + n - 1 <= t <= m * n`.
[Competitive scoring](execution.md) can use this maximum before decoding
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
