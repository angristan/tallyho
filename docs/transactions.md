# Multi-segment transactions

A commit publishes all its documents, deletes and optional checkpoint together.
IDs must be unique across the whole batch, including deletes. The returned
generation is the last segment ID. For example, a three-segment commit after
generation 7 returns 10. Readers see generation 7 or 10. Generations 8 and 9
identify files within the new snapshot.

`commit_with_payload` and `commit_typed_with_payload` replace the checkpoint.
An empty string clears it. Plain commits and merges retain it. Read
`payload(index)` on the same snapshot as the documents it describes.
The checkpoint can contain up to 512 KiB of UTF-8. JSON escaping, the
schema, analyzer, segment IDs and framing all count toward the separate
1 MiB manifest limit. For example, 512 KiB of double quotes exceeds it.

## Building segments

Small appends build one segment directly. Larger batches and merges target
16 MiB of uncompressed JSON per segment, counting each projected document
and delete ID. Compression does not change this target.
A record can occupy a segment by itself. If building or writing a segment hits
a size limit, the writer bisects the group and retries. A single record that
still exceeds a hard limit fails the transaction with `Limit`. The manifest
size limit and available generation numbers also constrain a transaction.

Compaction decodes live rows into one chunk at a time. It can hold the next
row while flushing the previous chunk. The target measures input bytes;
index metadata, the builder's postings and temporary buffers use additional
memory. A suffix merge also tracks distinct deleted IDs to keep older rows
hidden. It skips IDs with a live replacement. A full rewrite drops tombstones
and emits an empty segment if no rows survive. Appends still receive the
whole caller-owned batch and validate its IDs together.

## Publication and recovery

A direct append builds one segment before taking the exclusive lease.
It assigns the next ID under the lease. A split append first checks whether
the manifest can fit even one more ID and the requested checkpoint.
Split appends, buffered writes and merges stage files under `.txn-*` in
the index directory. Each builder claims a new directory atomically and
cleans up only its own files. Existing staging directories can belong to
active writers. Leave them in place while writers are running.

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

The writer persists the segment files, syncs the directory and atomically
replaces `CURRENT` for the whole batch. Only after durable publication can
it unlink superseded segments. Readers that already mapped those files
can continue using them.

A crash or failure can leave staging directories or unreferenced segment
files. Readers follow only `CURRENT`. If publication returns `Uncertain`,
reopen the index and check the generation and checkpoint before retrying.
