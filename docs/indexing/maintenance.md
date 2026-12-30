# Segment maintenance

| Task | Operation |
| --- | --- |
| Reduce the number of small segments once | [`maintain` or `maintain_report`](#merge-small-segments) |
| Check for merges as batches arrive | [`with_auto_merges`](#automatic-maintenance-during-batch-writes) |
| Rewrite a suffix or the whole index | [`merge_latest` or `compact`](#rewrite-a-specific-range) |
| Reclaim interrupted builds under `.txn-*` | [`th gc-staging INDEX` or `garbage_collect_staging`](#collect-abandoned-staging-files) |
| Reclaim unreferenced segments in the index root | [`th gc INDEX` or `garbage_collect_files`](#collect-unreferenced-segments) |

Merges preserve the application checkpoint. Open readers keep their pinned
snapshots until reload or close. Ordinary commits leave merge scheduling
to the application.

## Merge small segments

`maintain(root)` considers a suffix of at least eight small segments using
their sizes on disk. It returns `Some(generation)` only when it publishes
fewer segments than it selected. It returns `None` if no suffix qualifies,
the rewrite saves no segments, or a concurrent commit wins. `th maintain INDEX`
prints the new generation or `null`.

For the reason, run `maintain_report(root)?` or `th maintain-report INDEX`.
This runs one attempt and can publish a merge. For example:

```json
{"status":"Published","base_generation":8,"selected":8,"staged":1,"generation":9}
```

`base_generation` identifies the snapshot considered. `selected` counts
input segments. `staged` counts complete output segments, including work
that was discarded. Only `Published` has a non-null `generation`.

| Status | Meaning |
| --- | --- |
| `Ineligible` | No suffix met the count and size policy. |
| `NoReduction` | The selected rows need at least as many segments as the input. |
| `Stale` | A competing publication invalidated the attempt. |
| `Published` | The shorter suffix is durable. |

During a rewrite, maintenance checks for changes to `CURRENT` between
input segments, periodically within long scans and before building the
last chunk. It checks again before writing each output. A different
generation lets it stop early, even if a segment was already built in
memory. A write in progress can still finish. Every publication rechecks
the full manifest under the exclusive lease.

`with_maintenance(root) { ... }` runs that policy in a scoped task while
the caller works. It joins the task before returning the caller's result
and a separate maintenance result. `with_maintenance_report` does the
same with a `Result<MaintenanceReport, Error>`.
The [native test](../../tallyho/writer/merge_tests.blood) shows the required
task and filesystem services.

Eight 9 MiB documents can compress enough to qualify, yet
each needs its own segment under the 16 MiB uncompressed target. For
schemaless segments with one live compressed record each, maintenance
can check the decoded sizes first. If every record exceeds half the target,
no two can share a chunk. This returns `NoReduction` with `staged: 0`.
Other layouts can still require staging to determine the output count.
Repeating a check reads the snapshot again.

## Rewrite a specific range

`merge_latest(root, n)` rewrites the newest `n` segments once, preserving
the checkpoint and tombstones needed by older segments. Choose `1` through
`stats(reader).segments`. The result can span several chunks. A competing
publication returns `None`. Use `compact(root)` for a full rewrite with retries.
Both operations can publish even when the segment count stays the same.
See [transactions](transactions.md) for splitting and retry behavior.

## Automatic maintenance during batch writes

Use `with_auto_merges` for a stream of commits to one index.
Provide `std.sys.Fs` and `std.tasks.Tasks` (for example, `SystemFs` and
`PoolTasks`).

```blood
priv fn ingest(commits: tallyho.AutoCommits, batches: Vec<tallyho.Batch>)
    needs { std.sys.Fs } fails { tallyho.Error } {
    for batch in batches {
        let _ = tallyho.auto_commit(commits, batch, .None)?
    }
}
```

In the caller, capture the foreground result with `try` so both outcomes
are available even if a later commit fails:

```blood
let (writes, report) = tallyho.with_auto_merges(root) { commits =>
    try ingest(commits, batches)
}
```

Choose a function for the batch you have:

| Function | Input | Index |
| --- | --- | --- |
| `auto_commit` | `Batch` | Schemaless |
| `auto_commit_typed` | `TypedBatch` | Typed |
| `auto_commit_json` | [`JsonBatch`](../fields/import-json.md) | Typed |

Each takes `(commits, batch, checkpoint)` and returns the generation
published by that batch. Typed commits and JSON imports can share a
scope when they use the same schema and compatible analyzers. Pass
`.Some(checkpoint)` to publish a checkpoint with the batch, or `.None`
to preserve the current checkpoint. Each commit stands on its own. A
later error leaves earlier commits in place. If publication returns
`.Uncertain`, inspect the current index and checkpoint before retrying.

One worker per scope waits for successful commits. It runs [the merge
policy](#merge-small-segments) while the caller continues. A burst can
leave at most one more request queued. The worker checks the latest
snapshot on each request. When the callback returns, the scope closes
the queue, drains pending work and joins the worker. If the scheduler
runs the worker inline, the caller runs one check after the callback
returns, provided at least one commit succeeded. A slow merge can delay
return.

- `report.attempts` counts maintenance calls, including no-ops.
- `report.published` counts confirmed merge publications. A newer
  generation can invalidate a merge, and small or unsuitable segment
  sets can skip it. The worker waits for another request in either case.
- `report.ineligible`, `report.no_reduction` and `report.stale` count
  the three skip reasons above.
- `report.failures` counts maintenance errors. `report.first_error`
  retains the first one. Check this separately from `writes`; a merge
  failure alone is no reason to replay a successful batch.

A merge may advance the generation again before the caller reads it.
A buffered `Writer` can become stale, including from a merge. Its pending
changes stay on the original base. Resolve conflicts explicitly before
reapplying changes. Only the three functions above signal this worker.
Other writers can still publish during the scope. Independent scopes can
stage the same merge, but only one can publish from a given generation.
See the [concurrency and failure tests](../../tallyho/writer/automatic_tests.blood).

## Collect abandoned staging files

Run `th gc-staging INDEX` or call `tallyho.garbage_collect_staging(root)?`
to reclaim abandoned builds. It can run with active writers and pinned
readers, even before the first `CURRENT` exists. It requires an existing
directory and `LOCK`. It leaves the manifest, checkpoint and root segment
files alone. Use [segment collection](#collect-unreferenced-segments) for
files that already reached the index root.

Use a trusted, dedicated local index. Keep the root and `LOCK` stable and
reserve `.txn-*` and its contents for the engine. Collection relies on
stable file IDs, advisory locks and Unix unlink semantics. Checksums detect
accidental damage. They cannot protect against someone forging markers
or changing paths during collection.

The CLI prints a `StagingCollection` report. The numbers are directory
slots: `0` refers to `.txn-0` at collection time. A new build can reuse a
slot immediately. Never use the report as a deletion list.

```json
{"removed":[0],"busy":[1],"unmarked":[2],"skipped":[3],"unrecognized":0,"failed":[],"synced":true}
```

- `removed`: verified and removed the whole directory.
- `busy`: another process or a live `Prepared` transaction holds the
  ownership lock. The collector skips these without waiting.
- `unmarked`: no `OWNER` file. This includes earlier writers and crashes
  during setup or final cleanup. Leave these in place.
- `skipped`: ownership or contents could not be verified. Examples include
  a damaged marker, a changed file, a link or an unexpected child. A
  writer can also finish and remove its directory or marker before the
  collector opens it.
- `unrecognized`: number of other `.txn-` names, such as `.txn-01`.
  The collector ignores them.
- `failed`: an I/O operation failed, such as a denied read or unlink.
  Some files in that slot may already have been removed.
- `synced`: false if syncing the root after cleanup failed. Removed names
  might reappear after a crash. Check this and `failed` even on exit 0.
  A retry syncs the root even when it finds no slots.

The collector holds `LOCK` exclusively while checking the slots, which
can delay new readers and publication. A writer also locks its own `OWNER`
before writing a marker and keeps that descriptor until cleanup ends.
The collector takes that lock without blocking, rechecks identities,
and verifies the marker against the root, slot, directory and descriptor.
For every remaining file it checks the recorded name, identity, size and
contents before unlinking anything in that slot. It can recognize complete
steps of a multipart write. An unregistered temporary file or a short write
that cannot be verified keeps the entire slot. The marker is removed last.
After a failure, rerun the command to make a fresh check.

More than 262,144 root entries or 4,096 canonical slots returns `Limit`
before collection starts. A slot with more than 262,144 entries or a
marker larger than 64 MiB is skipped. Listings are materialized before
these checks. File verification reads at most 1 MiB at a time.

## Collect unreferenced segments

Run `th gc INDEX` or call `tallyho.garbage_collect_files(root)?` after
reconciling any uncertain commit. Writers already try to retire replaced
segments after durable publication. This explicit operation also finds
segments that reached the index directory before publication stopped.
It never runs automatically.

Use only a dedicated, trusted index on a filesystem with advisory locking,
directory sync and Unix unlink semantics. Keep the path and `LOCK` stable.
All processes changing published files must honor the same lease. Reserve
`seg-<id>.th` for Tallyho: a valid segment copied from another index with
the same generation and declarations can be indistinguishable from an
abandoned segment. Keep backups elsewhere. The lease cannot prevent an
outside process from swapping a file between verification and unlink.

Collection blocks new readers and publication during full verification.
Review the [safety and cost](#safety-and-cost) before scheduling it.

### Read the result

The CLI prints the `GarbageCollection` report as JSON. For example:

```json
{"generation":7,"removed":[2,8],"skipped":[9],"failed":[],"synced":true}
```

Here the collector unlinked `seg-2.th` and `seg-8.th` while generation 7
was current. Both gaps and IDs beyond the current generation can be
unreferenced. A later publication may reuse an ID. Never replay a report
as a deletion list.

A [pack](../storage/format.md#inline-frames-and-packs) counts as one file under
its first generation. A crash can leave `seg-9.th` on disk while the
visible `CURRENT` still contains generation 9 inline. In that case GC
can verify and remove the entire unpublished pack without changing
the visible rows. A pack with even one referenced frame stays intact.

- `removed` lists successful unlinks. Older readers retain their maps and
  may keep the space allocated until they close.
- `skipped` lists unreferenced canonical names that failed type, length
  or segment validation. Leave these alone until you identify them.
- `failed` lists unsuccessful removal attempts. Collection continues.
- `synced` is false if syncing the directory after successful unlinks
  failed. Some names may reappear after a crash. It defaults to true when
  there were no successful unlinks.

Check `failed` and `synced` even on CLI exit 0. After correcting an I/O
problem, rerun collection to recheck the current snapshot. A process crash
or CLI output failure can lose the report after some files were removed.

### Safety and cost

Collection holds one exclusive `LOCK` lease from reading `CURRENT` through
the final sync. It opens the complete snapshot and runs `verify`,
including on superseded records. Every referenced segment stays, even
with no live rows. A valid generation-zero manifest supports cleanup after a
failed first install.

The scan considers only direct children named `seg-<id>.th` with a
positive decimal `u64` and no leading zeros. It ignores other names and
never descends into staging directories. It skips symlinks and special
files. Each candidate must verify independently under the current schema
and analyzer, with its embedded generation matching the filename. Before
unlinking anything, collection syncs the directory to persist the visible
`CURRENT` rename even after an `Uncertain` outcome. It leaves the manifest
and application checkpoint unchanged.

A library error occurs before any removal. `Missing` covers an absent
root, lock or manifest; `Invalid` covers an empty root or a non-directory
root such as a final symlink. Snapshot validation propagates errors such
as `Corrupt` (including missing live segments) and `Unsupported`. File
access, invalid lock or manifest file types and the initial sync can
return `Io`.

`Limit` applies to more than 262,144 directory entries, 4,096 unreferenced
canonical names or 4 GiB total candidate bytes passing the regular-file
and size checks (16 bytes through 256 MiB each). The entry limit applies
after the filesystem returns the listing. Normal snapshot limits still
apply. Budget memory for the listing, full snapshot verification and
individual candidate verification. The collector processes one candidate
at a time after closing its current snapshot.
