# Stored-record blocks

Readers accept standalone records and gzip blocks in the same segment.
The [writer](../../tallyho/index/builder.blood) tries 16 KiB blocks on
[packed multi-field segments](packed.md). Other general layouts default
to `WRITE_RECORD_BLOCKS = false`. On [short documents](../benchmarks/methods/storage.md#record-block-experiment),
blocks saved 29% of index bytes but made random gets about 12 times
slower. Each point lookup inflates the entire block, even for adjacent
IDs in separate calls. Verification and merges can reuse one inflated
block per segment traversal. The snapshot keeps no plaintext cache.

## Downgrading

Stop writers and keep a backup. A build with `WRITE_RECORD_BLOCKS = false`
can still write packed segments and record blocks. For indexes that cannot
select packed storage, run `th verify INDEX`, `th compact INDEX`, then
`th verify INDEX`. A full rewrite clears `RECORD_FORMAT` if every output
record stands alone. Otherwise rebuild from the original documents with
the target writer. Confirm that the target reader supports the remaining
[base versions and filters](format.md#compatibility) and run its
`verify` before resuming writes.

`CURRENT` carries the guard in its frame version only. The JSON is
unchanged. This protects against older writers that read only `CURRENT`
before appending. [Publication](../../tallyho/writer/transaction.blood) sets the
guard if any new segment contains blocks and preserves an existing guard
whenever any old segment survives. A partial merge can therefore leave
the guard set after replacing the last block. A full rewrite derives it
solely from the output. A block-enabled build can set it again.

In a CLI compatibility check, the prior build rejected `verify`, `stats`,
`compact` and `commit` on a guarded index without changing any files.
Appending a standalone segment preserved the guard. Rewriting with blocks
kept it; full compaction with the default writer cleared it. The prior
build then verified all 20 documents and appended successfully.

**Early prototype indexes:** `CURRENT` could be `0x3` while a segment
was `0x203`. The prior CLI rejected verification but successfully appended
to such an index. Ordinary appends do not scan retained segments to repair
a missing guard. Keep old writers away until the full rewrite above,
even if the manifest bit is already clear.

## Directory and data

In a segment with `RECORD_FORMAT`, the [row directory](../../tallyho/storage/directory.blood)
contains at least one block. Insert this descriptor immediately before
the first member's record length, after its ID in a row directory or
after its ID length in a [rectangular directory](packed.md#directory-and-tag-stripes):

```text
0x00 | count:varuint | raw:varuint | stored:varuint | gzip_crc32:u32le
```

The zero byte occupies an otherwise invalid length slot. The three
varints use canonical unsigned base-128 encoding. The `count` consecutive
rows starting here each retain their own ID, length word, CRC and field
metadata. Each length word is `raw_row_bytes << 1` with the low bit clear.
Each row CRC covers its UTF-8 ID bytes followed by its uncompressed encoded
record. Markers cannot nest.

The data section holds one gzip member for the run, in place of its
standalone records. Its plaintext is the concatenation of the unchanged
[record encodings](format.md#data) in row order. Advance the physical
cursor by `stored` once. Derive row offsets by summing raw row lengths
from zero. Standalone rows advance the physical cursor as usual.

- Open requires `2 <= count <= min(remaining rows, limit / 2)`,
  `2 * count <= raw <= limit` and `20 <= stored < raw`, in bytes for
  both sizes. The limit is 16,384 on packed segments and 4,096 elsewhere.
  Each row has at least two bytes; their lengths must sum
  to `raw`. Physical spans must exactly cover the records up to the FST.
- On access, check CRC-32 of the entire stored gzip member against the
  descriptor, inflate with a `raw` byte limit, require exactly `raw` bytes,
  then check the selected row CRC before decoding. Failures give `Corrupt`.
  Damage to the compressed bytes can make every row in the run unreadable.

## Writer policy

When grouping is enabled, the writer considers only segments with at least
four rows. It fills runs in order up to the segment's limit without splitting
records. Larger records stand alone. It tries gzip for runs with at least
two records and 512 raw bytes, reserving 11 bytes for the descriptor
(12 at exactly 16 KiB). It accounts for potential savings from individual
gzip and shorter length words. Each standalone gzip member needs at
least 20 bytes and its length word can shrink by at most two bytes.
Once the block wins even under those best-case savings, the writer
skips the remaining individual trials. If the run cannot beat standalone storage, it
falls back to individual records. Standalone records of at least 512 bytes
use gzip only if it shrinks them.
