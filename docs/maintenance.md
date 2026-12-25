# Segment maintenance

`maintain(root)` considers a suffix of at least eight small segments using
their sizes on disk. It returns `Some(generation)` only when it publishes
fewer segments than it selected. It returns `None` if no suffix qualifies,
the rewrite saves no segments, or a concurrent commit wins.

`with_maintenance(root) { ... }` runs that policy in a scoped task while
the caller works. It joins the task before returning the caller's result
and a separate maintenance result. A reader opened before the merge
continues to see its pinned generation. The host chooses when to run
maintenance; ordinary commits leave scheduling to the application.
The [native test](../tallyho/maintenance_tests.blood) shows the required
task and filesystem services.

For a stream of writes, [`with_auto_merges`](automatic-maintenance.md)
runs the policy after successful batch commits. The worker combines
pending requests and finishes before the scope returns. Check the
maintenance report separately from the result of your writes.

For example, eight 9 MiB documents can compress enough to qualify, yet
each needs its own segment under the 16 MiB uncompressed target. Maintenance
discards the staged files and leaves the generation and checkpoint unchanged.
Calling it again can repeat the staging work.

Use `merge_latest(root, n)` to request a specific suffix or `compact(root)`
to rewrite the whole index even when the segment count stays the same.
See [transactions](transactions.md) for splitting and retry behavior.

After an interrupted write, use [`th gc INDEX`](garbage-collection.md)
to verify and remove unreferenced segments in a trusted, dedicated index.
The operation holds the exclusive lease during verification. Check the
report for skipped files, failed removals and directory sync errors.
