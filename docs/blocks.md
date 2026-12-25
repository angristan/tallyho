# Posting lists in versions 2 and 3

The term dictionary supplies the length and CRC32 of the entire list.
Check the CRC before using the directory. Version 3 supports both the
compact header and the version 2 directory. Both use the same block payload.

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

1. A u32 document frequency `df`. An empty list ends here.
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

The first byte gives the minimum bit width
needed for the block's `row[i] - row[i-1] - 1` values. Pack those values
least significant bit first, with zero padding to the next byte. Width
zero represents consecutive rows. Widths 1, 2, 4 and 8 use 16-lane SIMD
for complete groups. Other widths and tails use scalar extraction.

Next come `(frequency, last position)` pairs in row order as canonical
unsigned varints. The remaining stream holds `frequency - 1` unsigned
varints per row: the first position and then positive deltas. A singleton
needs no bytes in this stream. For example, `[0, 4, 9]` stores `(3, 9)`
and deltas `0, 4`.

When the pairs occupy exactly two bytes per posting, the reader checks
that each byte is below 128 and reads the values directly. Both paths
check frequencies, last positions, totals, row endpoints and gap widths.

## Validation and limits

`block_bounds` checks the directory and reads no payloads. `skip_blocks`
uses the compact frame or binary-searches group and block endpoints for the first candidate in
`[start, end)`. It validates the counts of each visited block. `block_counts`
checks all counts, including the exact frequency maxima and row endpoints.
Neither operation interprets position deltas. Use `decode_blocks` for an
integrity check: it validates all streams before allocating posting vectors.
Partial reads assume a verified list and cannot detect inconsistent bytes
in streams they skip.

The encoded list and the estimated expanded list each have a 256 MiB
limit. Expansion charges 64 bytes per posting plus eight per occurrence,
as in v1. The writer measures both sizes before reserving output. Readers
bound `df` before computing table sizes and check cumulative occurrence
counts against the remaining expansion budget.
