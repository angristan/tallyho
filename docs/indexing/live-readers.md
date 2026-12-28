# Publish in memory or refresh a disk reader

Use `MemoryIndex` for a small, mutable collection that lives in your process.
Use `AutoReader` to follow commits to a disk directory between requests. Both
give you an ordinary `Index` for [search, retrieval and inspection](../contracts.md).
Neither runs a background refresh loop.

## Publish a batch in memory

```blood
priv fn example() -> tallyho.Document fails { tallyho.Error } {
    let memory = tallyho.open_memory(tallyho.Analyzer {})?
    defer tallyho.close_memory(move memory)
    let first = tallyho.Batch { documents: [
        tallyho.Document { id: "a", stored: "draft" },
        tallyho.Document { id: "b", stored: "obsolete" }
    ] }
    let _ = tallyho.commit_memory(mut memory, first, .Some("offset:1"))?
    let pinned = tallyho.pin_memory(memory)?
    defer tallyho.close(move pinned)

    let edits = tallyho.Batch {
        documents: [tallyho.Document { id: "a", stored: "published" }],
        deletes: ["b"]
    }
    let _ = tallyho.commit_memory(mut memory, edits, .Some("offset:2"))?
    // memory_view(memory) now has only the published document.
    tallyho.get(pinned, "a")?  // still the draft
}
```

For a [typed collection](../fields/typed-index.md), call `open_typed_memory(analyzer, schema)?`
and `commit_memory_typed(mut memory, batch, checkpoint)?` with a `TypedBatch`.
The publisher keeps its original analyzer and schema. Every batch must use
compatible analysis and the same schema, including on a delete-only commit.
Mixing typed and plain calls returns `Invalid`.

- A publisher starts at generation zero with no documents and an empty
  checkpoint. Each successful commit returns the next generation, even for
  an empty batch. Read `stats(index).generation` and `payload(index)` from
  the same view. Generations are local to one publisher.
- Each document replaces the whole record with its ID. Deleting a missing
  ID succeeds. Empty IDs and duplicate IDs anywhere in the batch, including
  across documents and deletes, return `Invalid`.
- `.None` preserves the checkpoint. `.Some(value)` replaces it; `.Some("")`
  clears it. The limit is 512 KiB. A returned error leaves all documents,
  the checkpoint and the generation unchanged.
- `memory_view(memory)` borrows the current index without copying. Finish
  using the view before the next commit or close. `pin_memory(memory)?`
  returns an independent copy that survives commits and `close_memory`.
  Close each copy with `close(move pinned)` or transfer it to a
  [cursor](../results/collectors.md). A commit needs exclusive access to the
  publisher. You can keep reading an independent copy during the commit.

Each commit rebuilds the live documents into one segment, including the
private values needed for indexed-only fields. The previous index stays
available until the replacement is ready. Allow space for both, the input
documents, builder scratch space and each pinned copy. The usual 16 MiB
document and 256 MiB encoded segment limits apply. Batch edits together to
avoid repeated rebuilds. For larger collections or durable checkpoints, use
a [disk writer](writer.md).

## Refresh a disk reader between requests

Open `open_index(root)?` once, then call `reload_if_changed(root, mut index)?`
after finishing all work on the previous view. For an untyped index, you
can start with `open_projected(root, tags)?` instead. Reload keeps the
[selected tags](../storage/packed.md#search-with-selected-tags) even after a full
reopen. Open a separate reader to change the selection.

A manual reload, a due `AutoReader` check and
[ANN refresh](../retrieval/ann.md#refresh-and-recovery) share the same disk checks.
Use the original directory throughout. The result of a manual reload
describes what happened to the reader:

| Disk state | `reload_if_changed` |
| --- | --- |
| Same manifest and matching pinned files | Returns `false` and keeps the view. |
| New generation with the old segment list as a verified, reusable prefix | Returns `true` after adding only the appended segments to the reader. |
| Compatible snapshot that cannot reuse the old mappings | Returns `true` after a full reopen, even at the same generation. |
| Check or open fails | Returns the error and keeps the previous view, including its generation and checkpoint. |

An append can span several commits. Tallyho resolves replacements and
deletes across them, hides superseded rows and updates ID lookups and
ranking statistics before the next search. Read `stats(index).generation`
and `payload(index)` from that same view. Other readers stay pinned.

Even an unchanged check inspects the retained files. The reader verifies
the contents of [packs](../storage/format.md#inline-frames-and-packs) again and
compares any retained inline frames byte for byte. An append can also
require updating old ID addresses or recomputing field totals when a
whole segment loses its last live row. Budget for a full reopen after a
merge that rewrites pinned segments, or when file identity or the format
prevents reuse. See [lease and compatibility checks](writer.md#readers-and-merges).

### Skip a contended reload

If a request can use the previous view while a writer holds the exclusive
lease, call `try_reload_if_changed(root, mut index)?` between requests.
It needs `{ std.sys.Fs }`, fails with `tallyho.Error` and returns a
`ReloadStatus`:

- `.Busy`: the shared lease would block. The reader keeps its snapshot.
  Retry later if you need to catch up.
- `.Unchanged`: the manifest and retained files passed the usual checks.
- `.Reloaded`: the reader installed an append or reopened the snapshot,
  preserving any tag selection. A reopen can keep the same generation.

For example, serve the pinned document on `.Busy` and let the caller see
whether the freshness check ran:

```blood
priv fn read_latest_available(root: str, mut index: tallyho.Index, id: str)
    -> (tallyho.ReloadStatus, tallyho.Document)
    needs { std.sys.Fs } fails { tallyho.Error } {
    let status = tallyho.try_reload_if_changed(root, mut index)?
    (status, tallyho.get(index, id)?)
}
```

Only lease contention yields `.Busy`. A missing `LOCK` returns `.Missing`;
other lock failures such as denied access return `.Io`. A failed reload
keeps the previous reader usable. Opening `LOCK`, checking files and loading
data can still wait on storage. If a request must avoid a disk refresh
altogether, use the pinned reader directly.

### Serve the old view while preparing a reload

Use `with_reload` when you can wait for the shared lease at the end of
the call. The callback runs once with the old view, even if preparation
has already finished. Return independent results for the lookup and reload:

```blood
priv fn read_during_reload(root: str, mut index: tallyho.Index, id: str)
    -> (Result<tallyho.Document, tallyho.Error>, Result<bool, tallyho.Error>)
    needs { std.sys.Fs, std.tasks.Tasks } {
    tallyho.with_reload(root, mut index) { pinned, _ => try tallyho.get(pinned, id) }
}
```

After the callback returns, Tallyho joins the task and installs any change.
`.Ok(true)` means an append or reopen succeeded. `.Ok(false)` means the
snapshot matched. `.Err(error)` leaves the old view usable. A later commit
can already exist by the time the prepared snapshot is installed.

The callback's second argument borrows a `ReloadProgress`. Poll with
`reload_ready(progress)` or wait up to `timeout_ns` nanoseconds with
`reload_ready(progress, timeout_ns)`. Readiness includes failed preparation.
Installation can still fail. A timeout neither cancels the task nor bounds
the join.

Allow a spare worker for overlap. A scheduler can run preparation inline
before the callback. Never hold the writer lease while waiting for
`with_reload` or depend on the callback to release it.

## Refresh at the start of a request

Open `open_auto_reader(root, 0)?` once to check `CURRENT` on every request.
For less frequent checks, pass an interval in nanoseconds:
`open_auto_reader(root, 250_000_000)?` checks after 250 ms. The interval
runs from the monotonic start time of the last successful check, including
opening. Arrange `defer close_auto_reader(move reader)`
in the scope that owns the reader, outside the request loop.

```blood
priv fn first_match(mut reader: tallyho.AutoReader, query: tallyho.Query)
    -> Option<tallyho.Document> needs { std.sys.Fs } fails { tallyho.Error } {
    let index = tallyho.request_index(mut reader)?
    let page = tallyho.search(index, query)?
    if page.hits.is_empty() { return .None }
    .Some(tallyho.get(index, page.hits[0].id)?)
}
```

When a check is due, `request_index` waits for the shared lease. To skip
a busy lease, call `try_check_reader(mut reader)?` once, then borrow
`current_index(reader)` without checking again. The call needs
`{ std.sys.Fs }`, fails with `tallyho.Error` and returns a `RefreshStatus`:

| Status | What happened |
| --- | --- |
| `.Skipped` | The interval has not elapsed. No disk check ran. |
| `.Busy` | The lease would block. The check remains due. |
| `.Unchanged` | The manifest and pinned files matched. |
| `.Reloaded` | An append or full reopen succeeded. |

Both paths share one interval. Only `.Unchanged` and `.Reloaded` restart
it on the try path. Storage I/O can still block. Use `current_index`
directly if you need to avoid disk checks altogether.

Use one view for all searches, previews and fetches in a request. It stays fixed even if a
writer commits or compacts meanwhile. End the borrow before the next
request or close. For overlapping requests, use separate readers or
coordinate access. For a cursor spanning requests, use a separate
`open_index(root)?` and pass ownership to `pages`.

A due check reads the manifest only after acquiring a shared lease.
Idle readers do no work. A commit can race a check, and a
long request keeps its original view. The interval controls check timing;
it gives no deadline for a particular document to appear.

Both calls propagate errors. To serve the last good
view without checking disk, borrow `current_index(reader)`. The next
request retries immediately. Opening and refreshing can leave corruption
in unread data streams undetected. Use [`verify(index)?`](../storage/format.md#verification)
to scan the pinned snapshot. Run `th verify INDEX` to open the current
files and check them, including changes since the reader copied any
inline or packed frames.
