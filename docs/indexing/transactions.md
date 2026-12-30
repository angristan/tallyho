# Multi-segment transactions

A commit publishes all its documents, deletes and optional checkpoint together.
IDs must be unique across the whole batch, including deletes. The returned
generation is the last segment ID. For example, a three-segment commit after
generation 7 returns 10. Readers see generation 7 or 10. Generations 8 and 9
identify segments within the new snapshot.

`commit_with_payload`, `commit_rebuild`, `commit_typed_with_payload` and
`commit_json_with_payload` replace the checkpoint.
An empty string clears it. Plain commits and merges retain it. Read
`payload(index)` on the same snapshot as the documents it describes.
The checkpoint can contain up to 512 KiB of UTF-8. JSON escaping, the
schema, analyzer, segment IDs and framing all count toward the separate
1 MiB manifest header limit. For example, 512 KiB of double quotes exceeds it.

## Rebuild from a source scan

Use [`commit_rebuild(root, batch, checkpoint)`](../../tallyho/writer/rebuild.blood)
for an untyped rescan that can replace most or all of an index. **Omitted
IDs survive.** List confirmed removals in `batch.deletes`. For example,
given live IDs `a` and `b`:

| Batch | Result |
| --- | --- |
| Upsert `a` and `c` | Append a segment. Keep `b` and the older files. |
| Upsert `a` and `c`, delete `b` | Publish only the new segments. The delete no longer needs a tombstone. |
| Delete `a` and `b` | Publish an empty segment with the new checkpoint. |

Tallyho checks the live IDs against the same set it builds to reject
duplicates. If another writer publishes during staging, it discards
that attempt and checks the new snapshot before retrying. An unrelated
new ID prevents a full replacement. As with ordinary commits, a later
upsert or delete wins for the same ID. Coordinate concurrent scans if
the order of their checkpoints matters.

The check costs an extra projected open and up to one pass over the
live IDs. Use `commit_with_payload` for incremental edits. To remove
all prior rows unconditionally within a buffered transaction, use
[`delete_all`](writer.md#buffer-rules).

## Building segments

An append first tries one segment if the encoded batch fits in 16 MiB or
contains at most one change. Larger appends, [buffered writes](writer.md)
and merges group changes by the JSON size of each [logical projection](../storage/builder.md)
and delete ID. The default target is 16 MiB per segment before compression.
A [buffered writer](writer.md#choosing-limits) can lower this target with
`WriterLimits.target_segment_bytes`. Both `prepare` and direct writer
commits use that setting. Smaller targets can increase the generation
advance and the space needed for segment IDs in the manifest. All chunks
still publish in one transaction. Batch appends and compaction keep their
own default target.

For a batch append, Tallyho validates IDs across all documents and deletes
before splitting. Each chunk borrows its document slice and the
corresponding sizes. A split or retry reuses the analyzer plan. For an
untyped batch the initial size check adds the JSON envelope, separators
and escaped delete IDs to the measured document sizes.

Indexed fast text counts once per occurrence, including in writer buffering.
The initial batch check can count both copies and send a batch to staging
even when its logical projections fit in one segment.

For schemas with [registered JSON](../fields/json-fields.md#limits), a build
with multiple documents also charges the packed JSON rows alongside the
logical documents against the selected target. This can force another split.
Standalone in-memory indexes build one segment and skip this target. The per-document
checks and 256 MiB framed segment limit still apply.

A record can occupy a segment by itself. If building or writing a segment hits
a size limit, the writer bisects the group and retries. A single record that
still exceeds a hard limit fails the transaction with `Limit`. The manifest
size limit and available generation numbers also constrain a transaction.

Compaction decodes live rows into one chunk at a time. It can hold the next
row while flushing the previous chunk. The chunk target excludes postings,
temporary buffers and most index metadata. A suffix merge also tracks
distinct deleted IDs to keep older rows
hidden. It skips IDs with a live replacement. A full rewrite drops tombstones
and emits an empty segment if no rows survive. Appends still receive the
whole caller-owned batch and validate its IDs together.

## Small commits

Once an index has at least eight segments, a nonempty direct append
that produces one frame of at most 32 KiB can store it in `CURRENT`.
A synchronous [buffered writer](writer.md) can do the same when the
pending input fits both 32 KiB and its chunk target, no reset is pending
and the encoded frame fits. Empty commits, explicit `prepare`, split
writes and merges keep external files. Inline appends and spills advance
the generation and preserve each segment's rows, tombstones and scoring
statistics. A merge can discard obsolete rows and change physical statistics.

In the common case the writer syncs one temporary manifest, renames
it to `CURRENT` and syncs the directory. This saves the separate segment
publication but rewrites the inline frames on each commit. Since 0.12,
the writer compresses runs of two or more frames when that saves bytes.
A run holds up to 24 frames or 192 KiB including length prefixes,
measured before compression. If the next small
frame would exceed either limit or follow a gap, the writer first saves
the previous run as a durable [pack](../storage/format.md#inline-frames-and-packs).
The new manifest references the pack and starts a fresh run. The writer
uses ordinary files once it reaches the pack descriptor limit.

Both paths use the same exclusive lease and `.Stable` publication.
On Linux, expect two `fsync` calls for an inline commit and four when
it seals a pack. Storage stalls can still delay either path. The
[0.13 measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-013.md#write-latency) separate
syncs, locking and other work and revisit the [0.12 increase in tail
latency](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-012.md#ten-pairs-of-mixed-runs-at-10m).

The buffered writer checks whether the escaped checkpoint and segment
IDs fit by encoding just the JSON header. It checks the complete
manifest and compresses the run at installation. The direct single-batch
path already encoded the manifest once. Both paths produced identical
manifests and packs in the 100-commit replay.

## Publication and recovery

A direct append builds one segment before taking the exclusive lease.
It assigns the next ID under the lease. A split append first checks whether
the manifest can fit even one more ID and the requested checkpoint.
Split appends, buffered writes outside the inline path and merges stage
files under `.txn-*` in the index directory. Each builder claims a new
directory atomically and locks its `OWNER` file for the lifetime of the
build. Before writing a segment, it records the temporary and final names,
file identity, size and checksums. The marker is private staging metadata;
the format of published files is unchanged. For interrupted builds use
[staging collection](maintenance.md#collect-abandoned-staging-files).

At installation the writer reads the current manifest under the exclusive
lease. For staged files it checks the base generation before comparing
schema and analysis. If another writer won, a split append rebuilds with
fresh IDs and `compact` retries from a new snapshot. Buffered publication,
`merge_latest` and opportunistic maintenance return `None`.

The writer encodes the final manifest with all new IDs before installing
any segment. A manifest size failure leaves an existing `CURRENT` unchanged
and a fresh directory unbound. On first use, once the final manifest fits,
the writer saves an empty generation zero with the chosen schema and
analyzer. A later failure can leave that readable manifest in place.
Compaction can rewrite this empty snapshot. If `CURRENT` disappears
before installation, compaction returns `Missing` and leaves it absent.

The writer persists any new external files and syncs the directory
before atomically replacing `CURRENT` for the whole batch. A failed
pack install returns `Io`. A complete pack left before the manifest
rename is unreferenced; readers still see the previous inline frames.
A failure after the manifest rename can return `Uncertain`. Only after
durable publication can the writer unlink superseded files. Open readers
keep their pinned mappings and owned frames.

For [segment frames](../storage/format.md#framing) larger than 64 KiB, the
[writer](../../tallyho/storage/storage.blood) sends the prefix, directory, data and
checksum directly to the same temporary file. This avoids allocating a
second buffer the size of the segment. The checksum still covers the
prefix and directory. A failed write aborts the temporary file. The
[boundary tests](../../tallyho/writer/writer_boundary_tests.blood) inject a failure at
each write and at file sync, then compare the retry with the single-buffer
encoding.

A successful replacement retires the old files from `CURRENT`. Physical
removal is best effort. A crash or I/O error can leave staging directories
or [unreferenced segment files](maintenance.md#collect-unreferenced-segments). Readers follow
only `CURRENT`. If publication returns `Uncertain`,
reopen the index and check the generation and checkpoint before retrying.

## Exercise the hard limits

The optional [native stress fixture](../../tests/hard_cap_tests.blood) builds
real segments one byte below, exactly at and one byte above 256 MiB. It
checks the manifest, checkpoint, pinned and reopened data, staged files,
the 16 MiB chunk target, writer rejection and rollback. It uses long
synthetic delete IDs to control the encoded size. A separate case checks
the [selective vector filter](../retrieval/ann.md#large-quantized-graphs) with two
sparse tags and 200 segments. It exercises the mask cutoff at 2,000,000
and 2,000,001 physical rows while keeping 200,180 live vectors.
Run it in a disposable copy with the matching Blood packages available:

```sh
cp tests/hard_cap_tests.blood tallyho/
blood test tallyho/hard_cap_tests.blood --engine native --release --timeout 150
```

The original byte-limit cases passed with 4 GiB of RAM and 2 GiB of
temporary storage. See [recovery tests](../../tests/recovery.py) for
interrupted operations.
