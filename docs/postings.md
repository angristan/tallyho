# Positional postings, format 1

Each dictionary span holds one list for a `(field, term)` pair. The segment
supplies the version, checksum, span length and row count. The caller checks
the list's document frequency against the dictionary.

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

After the rows, read one occurrence record per row in order. The frequency
is positive. The first position is absolute and zero-based; the remaining
`frequency - 1` values are positive gaps from the preceding position.

For example, rows `0, 1, 8` with positions `[0, 128]`, `[5]`, `[0]` encode as:

```
03  00 01 81  02 00 80 01  01 05  01 00
df  rows      row 0        row 1  row 8
```

## Validation and limits

Rows increase across block boundaries and stay below the segment row count.
The positional decoder checks the complete span before allocating output. It rejects
truncation, trailing bytes, nonminimal integers, alternate block encodings,
invalid counts, out-of-range rows and overflowing sums with `Error.Corrupt`.
It uses a 128-row scratch array and repeats the scan to construct the result.
The frequency-only path scans once, appending one triple per validated row
without reserving from an unverified count. Both paths check the final
position against the corresponding field length in the index layer.

Both directions limit the encoded list to 256 MiB and require
`8 * document_frequency + sum(frequency) <= 33,554,432`. This charges 64 bytes
per posting plus 8 per position against a 256 MiB expansion budget. Actual
allocator overhead varies. The encoder reports `Error.Limit` for either cap
and `Error.Invalid` for invalid rows or positions.
