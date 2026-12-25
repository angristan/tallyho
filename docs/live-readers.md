# Publish in memory or refresh a disk reader

Use `MemoryIndex` for a small, mutable collection that lives in your process.
Use `AutoReader` to follow commits to a disk directory between requests. Both
give you an ordinary `Index` for [search, retrieval and inspection](contracts.md).
Neither starts a worker.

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

For a [typed collection](typed-index.md), call `open_typed_memory(analyzer, schema)?`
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
  [cursor](collectors.md). A commit needs exclusive access to the
  publisher. You can keep reading an independent copy during the commit.

Each commit rebuilds the live documents into one segment, including the
private values needed for indexed-only fields. The previous index stays
available until the replacement is ready. Allow space for both, the input
documents, builder scratch space and each pinned copy. The usual 16 MiB
document and 256 MiB encoded segment limits apply. Batch edits together to
avoid repeated rebuilds. For larger collections or durable checkpoints, use
a [disk writer](writer.md).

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

Call `request_index` once per request. Keep the borrowed view for all
searches, previews and fetches in that request. It stays fixed even if a
writer commits or compacts meanwhile. End the borrow before the next
request or close. For overlapping requests, use separate readers or
coordinate access. For a cursor spanning requests, use a separate
`open_index(root)?` and pass ownership to `pages`.

The first request at or after the interval checks the manifest under a
shared lease. Idle readers do no work. A commit can race a check, and a
long request keeps its original view. The interval controls check timing;
it gives no deadline for a particular document to appear.

The reader pins new files under the lease, then opens the replacement
before releasing the old mappings. On failure `request_index` returns
the error. The caller can explicitly use `current_index(reader)` to serve
the last good view without disk access. The next request retries immediately.
Opening checks the same structures as `open_index`; later reads can still
discover corrupt data. Use `verify(index)?` for a full scan.

Keep the directory in place. The reader rejects a generation rollback,
different segment IDs, storage guards or checkpoint at the same generation,
and incompatible analysis or schema. These checks cannot identify an unrelated index with
matching metadata. Existing `open_index` readers keep their manual
[reload behavior](writer.md#readers-and-merges).
