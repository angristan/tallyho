# Buffered writes

Use `open_writer` to collect changes by stable document ID. A writer remembers
the generation it opened and holds no lock between calls. It can create an
index directory under an existing parent. Use the same directory throughout
its lifetime. Opening checks the analyzer against an existing index using the
same analyzed synonym mappings as `commit`.

For a [typed index](typed-index.md), call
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
- `delete_all` discards pending changes and marks every base segment for
  replacement. Upserts after that point survive. Even an empty replacement
  publishes a new generation. `rollback` clears all pending work, including
  this marker, and retains the original generation.
- Pending changes fit at most `WRITER_IDS` (100,000 distinct IDs) and
  `WRITER_BYTES` (64 MiB of JSON document or delete-ID bytes). Replacing a
  change releases its previous charge. Each document is limited to 16 MiB.
  Typed writes charge the projected document, including any retained source.
  Use smaller batches or `delete_all` for larger workloads. Maps, duplicate
  key storage, the query snapshot, posting lists and staging buffers use
  additional memory. These limits measure input, not process memory.

## Publication and retries

`commit_writer` preserves the current payload. `commit_checkpoint` replaces
it, including when given an empty string. Checkpoints are limited to 512 KiB;
the entire framed manifest must also fit in 1 MiB. Preparation checks
the escaped checkpoint and declarations with one new ID before staging
[chunks](transactions.md), then checks again if the batch splits. At
publication the writer checks the generation and encodes the final manifest
under the exclusive lease before installing any segment. Even an empty
commit writes a segment. Success clears the buffer and advances the writer.

For separate staging and publication, `prepare(writer, .Some(checkpoint))`
or `prepare(writer, .None)` makes an independent, linear `Prepared` copy.
Consume it exactly once with `publish_prepared(move tx)` or
`abort_prepared(move tx)`. Changes to the writer, including rollback, leave
the prepared copy intact. Publication leaves the source writer unchanged;
open a fresh writer after success. No lease spans the two calls.

- A generation mismatch returns `None` without installing the staged files.
  This includes concurrent merges. Reopen the writer and reconsider the
  operations against the new snapshot. Never replay a stale list of matches.
  If a competing first commit advanced the generation, the stale writer
  gets `None` even with different declarations. If a recovered manifest has
  generation zero, incompatible analysis or schema returns `Invalid`.
- On staging or installation failure the buffer remains available. Fix the
  cause and retry if the generation is still current. A failed publication
  consumes the prepared handle, so stage again. Cleanup is best effort;
  crashes and I/O errors can leave unreferenced files.
- `Uncertain` means the manifest may already be visible. Reopen and reconcile
  generation, payload and application state before deciding whether to retry.

## Readers and merges

Call `reload_if_changed(root, mut reader)` with the same root passed to
`open_index`. It compares generations, returns `false` if equal and otherwise
opens a fresh snapshot before releasing the old one. A failed reload keeps
the reader valid. Generations are local to an index; avoid replacing the
directory or comparing unrelated readers. A later write can race the check.

`merge_latest(root, n)` rewrites the newest `n` segments once, preserving
the checkpoint and tombstones needed by older segments. Choose `1` through
`stats(reader).segments`. The result can span several chunks. A competing
publication returns `None`. Use `compact` for a full rewrite with retries.
Readers already open keep their pinned files until reload or close.
