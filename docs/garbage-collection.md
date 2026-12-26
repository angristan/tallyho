# Collect unreferenced segments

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

## Read the result

The CLI prints the `GarbageCollection` report as JSON. For example:

```json
{"generation":7,"removed":[2,8],"skipped":[9],"failed":[],"synced":true}
```

Here the collector unlinked `seg-2.th` and `seg-8.th` while generation 7
was current. Both gaps and IDs beyond the current generation can be
unreferenced. A later publication may reuse an ID. Never replay a report
as a deletion list.

A [pack](format-v3.md#inline-frames-and-packs) counts as one file under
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

## Safety and cost

Collection holds one exclusive `LOCK` lease from reading `CURRENT` through
the final sync. This blocks new readers and publication during full
verification. It opens the complete snapshot and runs `verify`, including
on superseded records. Every referenced segment stays, even with no live
rows. A valid generation-zero manifest supports cleanup after a failed
first install.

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
