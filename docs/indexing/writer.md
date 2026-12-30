# Buffered writes

Use `open_writer` to collect changes by stable document ID. A writer remembers
the generation it opened and holds no lock between calls. It can create an
index directory under an existing parent. Use the same directory throughout
its lifetime. Opening checks the analyzer against an existing index using the
same analyzed synonym mappings as `commit`.

For a [typed index](../fields/typed-index.md), call
`open_typed_writer(root, analyzer, schema)` and `upsert_typed(mut writer, input)`.
Mixing writer and upsert types fails with `Invalid`. Both kinds of writer
use the same delete, rollback and publication calls. Opening a fresh writer
checks that a first manifest with one segment ID would fit. Opening alone
leaves the directory unbound. An existing manifest supplies the writer's
declarations, even when the requested analyzer has an equivalent spelling.

```blood
pub fn replace_drafts(root: str, replacement: tallyho.Document, checkpoint: str)
    -> Option<u64> needs { std.sys.Fs } fails { tallyho.Error } {
    let writer = tallyho.open_writer(root, tallyho.Analyzer {})?
    let query = tallyho.parse("draft")?
    if tallyho.delete_query(mut writer, query)? is .None { return .None }
    tallyho.upsert(mut writer, replacement)?
    tallyho.delete_id(mut writer, "obsolete")?
    tallyho.commit_checkpoint(mut writer, checkpoint)?
}
```

`Some(generation)` means the changes and checkpoint were published together.
On `None`, check the latest checkpoint and decide whether to run the whole
function again. For example, another writer might have replaced a matching
draft with a published document. Rerunning the query protects that replacement.

## Buffer rules

- `upsert` replaces the whole document. `delete_id` records a tombstone even
  for an absent ID. The last successful operation per ID wins. The original
  `Batch` APIs still reject duplicate IDs.
- `delete_query` requires a clean buffer. It returns `Invalid` for pending
  changes, including `delete_all`. It visits every live match in the committed
  snapshot, ignoring pagination, and returns `Some(count)`. A new index has
  zero matches. A stale snapshot returns `None`. Errors leave the buffer
  unchanged. Subsequent ID operations can override the queued deletes.
  To include pending edits, use [`delete_query_pending`](#delete-by-query-with-pending-writes).
- `delete_all` discards pending changes and marks every base segment for
  replacement. Upserts after that point survive. Even an empty replacement
  publishes a new generation. `rollback` clears all pending work, including
  this marker, and retains the original generation.

## Append independent documents

Use `append_documents` for events or other records that can share an
application key. Store that key as a tag or typed field. The writer
generates a distinct ID for each input, even for two identical documents.
Use `upsert` or `upsert_typed` when a repeated ID should replace the
previous record.

```blood
pub fn add_events(root: str, checkpoint: str)
    -> Option<Vec<str>> needs { std.sys.Fs } fails { tallyho.Error } {
    let writer = tallyho.open_writer(root, tallyho.Analyzer {})?
    let event = tallyho.Document { id: "", stored: "opened" }
    let .Some(ids) = tallyho.append_documents(mut writer, [
        .Plain(event.clone()), .Plain(move event)
    ])? else { return .None }
    if tallyho.commit_checkpoint(mut writer, checkpoint)?.is_none() { return .None }
    .Some(move ids)
}
```

An untyped writer accepts `AppendDocument.Plain(Document)`. A typed writer
accepts `Typed(TypedDocument)` and `Json(source)` in the same group. The
first two require `id: ""`. `source` is a string containing a single
[schema-bound object](../fields/import-json.md). The group uses the writer's existing
ID and byte limits. Validation errors and stale bases leave earlier work
unchanged. An empty group returns `Some([])` without checking the base.

For a nonempty group the writer maps the base once, checks live and pending
IDs (including pending deletes) and returns **provisional IDs in input
order**. Batch records together to amortize that read. A subsequent upsert
or delete can target a provisional ID. `delete_all` clears the group along
with earlier pending changes.

Two writers can receive the same IDs. Keep them private until the matching
commit or prepared publication succeeds. After rollback or a stale result,
discard the IDs, reconcile the checkpoint and generate fresh IDs on retry.
For `Uncertain`, check the published checkpoint before retrying: repeated
appends can duplicate events. Treat published IDs as opaque and local to
one index. They survive compaction. See [the CLI example](../cli.md#append-independent-documents).

## Choosing limits

`open_writer` and `open_typed_writer` use `WriterLimits {}`. To lower
one or more limits, pass a final argument to `open_writer_with_limits`
or `open_typed_writer_with_limits(root, analyzer, schema, limits)`:

```blood
let limits = tallyho.WriterLimits {
    max_ids: 500,
    max_bytes: 8_388_608,
    target_segment_bytes: 2_097_152,
}
let writer = tallyho.open_writer_with_limits(root, tallyho.Analyzer {}, limits)?
```

| Field | Default and maximum | What it measures |
| --- | ---: | --- |
| `max_ids` | `WRITER_IDS` (100,000) | Distinct pending IDs, including deletes |
| `max_bytes` | `WRITER_BYTES` (64 MiB) | JSON bytes of pending documents and delete IDs |
| `target_segment_bytes` | 16 MiB | Target input per [segment](transactions.md#building-segments) |

Each setting is independent. Zero or a value above its maximum returns
`Invalid` before opening the directory. `writer_limits(writer)` returns a
copy. The settings stay with the writer across rollback, publication and
reload. They are never saved in the index.

The [writer](../../tallyho/writer/writer.blood) releases the previous charge for an
ID before charging its replacement. Typed writes charge the
logical projection, including any retained source. The 16 MiB document
limit still applies. Exceeding either buffer limit returns `Limit` and
leaves the previous buffer intact. This includes query deletes and entire
`apply_operations` or `apply_ordered` calls. The writer never flushes on
overflow. Choose smaller transactions only where a separate publication is
acceptable.

The segment target also applies when `delete_query_pending` builds a
temporary index of pending documents. One record can exceed the target.
Maps, duplicate keys, query snapshots, postings and staging buffers use
additional memory. These settings cannot cap process memory.

## Atomic groups

Use `apply_operations` when several edits must enter the buffer together.
For example, replace a document under a new ID and remove its old ID:

```blood
pub fn rename_document(mut writer: tallyho.Writer, old_id: str, replacement: tallyho.Document)
    fails { tallyho.Error } {
    tallyho.apply_operations(mut writer, [
        .DeleteId(old_id.clone()),
        .Upsert(replacement.clone()),
    ])?
}
```

The writer processes the `Vec<WriterOperation>` in order. Use `Upsert` for
a plain writer and `UpsertTyped` for a typed writer. Both accept `DeleteId`
and `DeleteAll`. The last operation for each ID wins. `DeleteAll` clears
earlier changes in the group and any work already pending in the writer.
An empty group leaves the buffer unchanged.

Each step must pass the same validation and size limits as an individual
call, even if a later step would replace the document or reset the buffer.
On the first error, the writer keeps its original documents, deletes, reset
marker and byte count. The group stages changes only for the IDs it touches.

Success leaves the group pending. Call `commit_writer` to publish all
pending work or `rollback` to discard it, including earlier groups.

## Delete by query with pending writes

Use `delete_query_pending(mut writer, query)?` to delete every match visible
at that point in the writer. A pending upsert hides the committed
version with the same ID, even when only the old version matches. Pending
deletes stay hidden. After `delete_all`, only later upserts can match.

`Some(n)` counts distinct IDs staged by this call. Repeating the same query
immediately returns `Some(0)`. A later upsert can restore any deleted ID.
The writer uses its analyzer and schema even before the first commit. As with
`delete_query`, `limit` and `offset` do not restrict deletion.

`None` means another generation has been published. A regressed generation
or a changed segment list, storage guard or checkpoint at the same generation
raises `Corrupt`. Incompatible declarations at that generation raise `Invalid`.
Both `None` and errors preserve all prior pending changes.

### Group writes and queries atomically

Pass a `Vec<OrderedOperation>` to `apply_ordered` when a failure in a later
step should undo earlier steps in the group. `Changes` takes the same edits
as `apply_operations`. `DeleteQuery` sees all preceding steps.

```blood
pub fn stage_replacement(mut writer: tallyho.Writer, query: tallyho.Query,
                         draft: tallyho.Document, replacement: tallyho.Document)
    -> Option<u64> needs { std.sys.Fs } fails { tallyho.Error } {
    tallyho.apply_ordered(mut writer, [
        .Changes([.Upsert(draft.clone())]),
        .DeleteQuery(query.clone()),
        .Changes([.Upsert(replacement.clone())]),
    ])?
}
```

The result sums the matches at each `DeleteQuery`. Deleting an ID, reinserting
it, then deleting it by query again counts twice. `DeleteId` and `DeleteAll`
add zero, and a reset leaves earlier counts intact. Only query steps check
for a stale base. A group without queries returns `Some(0)` on success;
`apply_operations` remains available for edits without filesystem access.

### Publication and cost

Success leaves changes pending. `commit_writer` checks the generation
again, so a concurrent publication can still make the commit stale.
Reconsider the entire sequence against the latest base before retrying.

Each [query step](../../tallyho/writer/ordered_delete.blood) puts temporary
in-memory upserts ahead of the pinned segments before resolving visibility.
Replacements can hide compact base rows through the same
[bitmap](../search/execution.md#snapshot-and-scoring) used by readers. The visitor
skips IDs already staged for deletion. A reset skips mapping committed
segments but still checks the generation.

Each step must fit the [writer limits](#choosing-limits), even if a later
step would free space. Temporary segments, maps and the private writer
copy used by `apply_ordered` consume additional memory. Keep groups small
when alternating writes with many queries.

## Checking a writer before a batch

Compare `writer_stats(writer).base_generation` and `writer_payload(writer)`
with the generation and application checkpoint used to compute your changes.
If either differs, reconsider the batch before buffering it. Both calls read
the writer's captured base. A competing publication leaves that pair unchanged.
Even a matching pair can become stale before publication.

`writer_payload` borrows the checkpoint as a `view str` (empty for a new
index). Clone it to keep a copy across writer mutations. `writer_stats` scans
the buffered IDs once. Its `pending_documents` and `pending_deletes` count
distinct IDs by their last operation. Their sum counts against `max_ids`;
`charged_bytes` counts against `max_bytes`. `reset` marks a pending
`delete_all`, so `dirty` can be true even with zero IDs and zero bytes.

Choose how to handle pending work before starting another batch:

- `rollback(mut writer)` discards pending work immediately and keeps the
  captured generation and checkpoint. It performs no filesystem access.
- `refresh_writer(mut writer)` loads a compatible base on a clean writer.
  Pending work returns `Invalid`.
- `rollback_and_reload(mut writer)` loads a compatible base before discarding
  pending work. Use it when you want to keep the batch if reloading fails.

Both reload operations use the same analyzer and schema checks as opening.
They adopt the manifest's declarations and checkpoint, keep the typed
projection and return the base generation. Reload requires the existing
directory and lock. Once the writer has a committed generation, it also
requires `CURRENT`. A lower generation returns `Corrupt`. At the same
generation the writer also returns `Corrupt` if the segment list, storage
guards, checkpoint, inline bytes or pack descriptors changed. A reader
can [reopen a changed layout](#readers-and-merges) at the same generation.
Any failure leaves the writer unchanged. These checks cannot identify an
unrelated index with matching metadata, so keep the index directory in place.

## Publication and retries

For a periodic flush, `commit_if_dirty(mut writer)` returns a `WriterCommit`:

- `Clean` skips all filesystem access and makes no freshness check.
- `Stale` keeps the pending work and the captured base. Reconcile the batch
  against the latest snapshot before retrying.
- `Published(generation)` advances the base, preserves the checkpoint and
  clears the buffer.

Dirty flushes use `commit_writer` and propagate its errors. To advance only
the application checkpoint, call `commit_checkpoint` on a clean writer.

`commit_writer` preserves the current payload. `commit_checkpoint` replaces
it, including when given an empty string. Checkpoints are limited to 512 KiB;
the JSON manifest header plus 16 framing bytes must fit in 1 MiB. Preparation
checks the escaped checkpoint and declarations with one new ID before staging
[chunks](transactions.md), then checks again if the batch splits. At
publication the writer checks the generation and encodes the final manifest
under the exclusive lease before installing any segment. Even an empty
commit writes a segment. Eligible [small commits](transactions.md#small-commits)
can store their segment in `CURRENT`. Success clears the buffer and
advances the writer.

For repeated small commits, keep the same writer open. It retains up
to 32 KiB of the last successful inline `CURRENT`. Under the exclusive
lease it reads the file again and reuses the decoded base only on an
exact byte match. A different encoding goes through normal decoding
and validation. A larger manifest, staged commit or base refresh drops
the saved bytes. Rollback of pending changes preserves the base.

For separate staging and publication, `prepare(writer, .Some(checkpoint))`
or `prepare(writer, .None)` makes an independent, linear `Prepared` copy.
Consume it exactly once with `publish_prepared(move tx)` or
`abort_prepared(move tx)`. Changes to the writer, including rollback, leave
the prepared copy intact. Publication leaves the source writer unchanged;
after success, open a fresh writer or refresh a clean one. If the source
still holds the published batch, check for later edits before using
`rollback`. The prepared copy holds its private staging lock until
publication or abort. It releases the index lease between calls, so other
writers can publish and [staging collection](maintenance.md#collect-abandoned-staging-files)
can skip the live copy.

- A generation mismatch returns `None` without installing the staged files.
  This includes concurrent merges. Reopen the writer and reconsider the
  operations against the new snapshot. Never replay a stale list of matches.
  If a competing first commit advanced the generation, the stale writer
  gets `None` even with different declarations. If a recovered manifest has
  generation zero, incompatible analysis or schema returns `Invalid`.
- At the same generation the segment IDs, storage guards, checkpoint,
  inline bytes and pack descriptors must still match the prepared base.
  A change returns `Corrupt` before any staged segment is installed.
  This also applies to a staged merge.
- On staging or installation failure the buffer remains available. Fix the
  cause and retry if the generation is still current. A failed publication
  consumes the prepared handle, so stage again. Cleanup is best effort;
  crashes and I/O errors can leave unreferenced files.
- `Uncertain` means the manifest may already be visible. Reopen and reconcile
  generation, payload and application state before deciding whether to retry.

## Read while a commit runs

Use `with_commit` for one schemaless `Batch` or `with_writer_commit` for a
buffered writer (plain or typed). Both need `{ std.sys.Fs, std.tasks.Tasks }`.
They fork one commit, call your foreground callback once and join the commit
before returning, even if the callback finishes early. With `std.tasks.PoolTasks`
the two can overlap. A scheduler can also run the commit inline before the
callback starts. Keep the work independent of which runs first.

For example, borrow an already open reader and return the lookup and commit
results separately:

```blood
priv fn publish_and_read(root: str, batch: tallyho.Batch, index: tallyho.Index)
    -> (Result<tallyho.Document, tallyho.Error>, Result<u64, tallyho.Error>)
    needs { std.sys.Fs, std.tasks.Tasks } {
    tallyho.with_commit(root, batch, .None) { _ => try tallyho.get(index, "a") }
}
```

The lookup sees the pinned version, even if the commit has already replaced
`"a"`. Use `try` inside the callback to return a fallible operation as a
value. A lookup error does not cancel the commit. Check the commit result
before acknowledging the write.

- `with_commit(root, batch, checkpoint)` borrows the batch and returns
  `(work_result, outcome)`. The outcome is `.Ok(generation)` or `.Err(error)`.
- `with_writer_commit(move writer, checkpoint)` returns
  `(writer, work_result, outcome)`. Use the returned writer after the join.
  `.Ok(.Some(generation))` advances its base and clears pending changes.
  `.Ok(.None)` means a stale base. Both a conflict and `.Err(error)` keep
  the base and pending work. For `.Err(.Uncertain)` on either API, reconcile
  the visible snapshot before retrying as described [above](#publication-and-retries).

Both calls take an `Option<str>` checkpoint. `.None` preserves it,
`.Some(value)` replaces it and `.Some("")` clears it. A clean writer
still attempts publication.

The callback borrows `CommitProgress` only for the call. Use
`commit_finished(progress)` to poll or `commit_finished(progress, timeout_ns)`
to wait up to the supplied number of nanoseconds. Zero polls. `true` means
the attempt ended, including on conflict or error. A timeout returns `false`;
the commit continues and the scope still joins it. Slow storage can delay
the join. To keep serving the pinned view when publication holds the lease,
use [try_reload_if_changed](live-readers.md#skip-a-contended-reload) between
requests. See [measurements during long syncs](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/foreground-015.md)
for the difference between foreground response time and time until
the commit joins.

## Readers and merges

Use `committed_generation(root)?` as a notification hint. It reads
`CURRENT` without taking a lease or mapping segments. A successful read
doesn't guarantee that the segments can be opened. Generations are local
to one directory, and another publication can race any check.

For any full or projected disk reader, including a parallel open, call
`reload_if_changed(root, mut reader)?` with the original root. A rollback
or a change to the segment list, storage guards or checkpoint at the same
generation returns `Corrupt`. Incompatible analysis or schema returns
`Invalid`. A failed reload leaves the old reader usable.

Choose how to handle a writer holding the exclusive lease.
`reload_if_changed` waits. `try_reload_if_changed` returns `.Busy` and
leaves the reader pinned. [`with_reload`](live-readers.md#serve-the-old-view-while-preparing-a-reload)
can overlap that wait with reads of the old snapshot. It joins before
returning and can run inline. Release the exclusive lease before calling
it. A commit after pinning needs another refresh.

During [refresh](live-readers.md#refresh-a-disk-reader-between-requests),
Tallyho holds one shared lease on `LOCK` while it reads the manifest,
checks the old files and pins any new mappings. It checks that `LOCK`
still names a regular file with the held lock's file identity before
releasing the lease, including on an unchanged result. A missing lock
identity or detected lock replacement returns `Io`. Metadata decoding
and live-row resolution run after the lease ends. Keep the root and
`LOCK` in place and published segments immutable. The check cannot make
directory swaps safe.

An unchanged result (`false`) requires matching segment files as well as
a matching manifest. Tallyho compares each retained file's device and
file number, type, length, mode, modification time and change time with
the metadata captured when mapping it. Missing file identity, a zero
change timestamp or a mismatch forces a full reopen. A missing segment
listed in `CURRENT` returns `Corrupt`.

The reader owns copies of inline and packed frames. Reload compares
retained inline bytes and rereads and validates retained packs even
when the file metadata matches. If a newer manifest moves inline
frames into a pack, the old reader can reuse them after checking their
bytes against the pack. A change to this layout at the same generation
requires a full reopen so file counts and byte totals stay current.

For a newer generation, reuse requires the old segment IDs in the same
order at the start of the manifest, matching files and no loss of storage
guards. Tallyho reopens the full snapshot for legacy segment versions
below 3, versions 10 and above with snapshot-wide JSON posting limits,
or an empty reader using direct ID lookup. Both a successful append and
a successful full reopen return `true`.

See [segment maintenance](maintenance.md#rewrite-a-specific-range) to
rewrite the newest segments or compact the entire index.
