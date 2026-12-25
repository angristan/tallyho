# Segment maintenance

`maintain(root)` considers a suffix of at least eight small segments using
their sizes on disk. It returns `Some(generation)` only when it publishes
fewer segments than it selected. It returns `None` if no suffix qualifies,
the rewrite saves no segments, or a concurrent commit wins.

For example, eight 9 MiB documents can compress enough to qualify, yet
each needs its own segment under the 16 MiB uncompressed target. Maintenance
discards the staged files and leaves the generation and checkpoint unchanged.
Calling it again can repeat the staging work.

Use `merge_latest(root, n)` to request a specific suffix or `compact(root)`
to rewrite the whole index even when the segment count stays the same.
See [transactions](transactions.md) for splitting and retry behavior.
