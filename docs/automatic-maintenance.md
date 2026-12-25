# Automatic maintenance during batch writes

Use `with_auto_merges` for a stream of commits to one index.
Provide `std.sys.Fs` and `std.tasks.Tasks` (for example, `SystemFs` and
`PoolTasks`). Existing commit functions keep their current behavior.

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
| `auto_commit_json` | [`JsonBatch`](import-json.md) | Typed |

Each takes `(commits, batch, checkpoint)` and returns the generation
published by that batch. Typed commits and JSON imports can share a
scope when they use the same schema and compatible analyzers. Pass
`.Some(checkpoint)` to publish a checkpoint with the batch, or `.None`
to preserve the current checkpoint. Each commit stands on its own. A
later error leaves earlier commits in place. If publication returns
`.Uncertain`, inspect the current index and checkpoint before retrying.

One worker per scope waits for successful commits. It runs [the
maintenance policy](maintenance.md)
while the caller continues. A burst can leave at most one more request
queued. The worker checks the latest snapshot on each request. When the
callback returns, the scope closes the queue, drains pending work and
joins the worker. A slow merge can delay return.

- `report.attempts` counts maintenance calls, including no-ops.
- `report.published` counts confirmed merge publications. A newer
  generation can invalidate a merge, and small or unsuitable segment
  sets can skip it. The worker waits for another request in either case.
- `report.failures` counts maintenance errors. `report.first_error`
  retains the first one. Check this separately from `writes`; a merge
  failure alone is no reason to replay a successful batch.

Merges preserve checkpoints and may advance the generation again before
the caller reads it. Open readers keep their snapshots until reloaded.
A buffered `Writer` can become stale, including from a merge. Its pending
changes stay on the original base. Resolve conflicts explicitly before
reapplying changes. Only the three functions above signal this worker.
Other writers can still publish during the scope. Independent scopes can
stage the same merge, but only one can publish from a given generation.
See the [concurrency and failure tests](../tallyho/automatic_tests.blood).
