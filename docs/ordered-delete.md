# Delete by query with pending writes

Use `delete_query_pending(mut writer, query)?` to delete every match visible
at that point in a [writer](writer.md). A pending upsert hides the committed
version with the same ID, even when only the old version matches. Pending
deletes stay hidden. After `delete_all`, only later upserts can match.

`Some(n)` counts distinct IDs staged by this call. Repeating the same query
immediately returns `Some(0)`. A later upsert can restore any deleted ID.
The writer uses its analyzer and schema even before the first commit. As with
`delete_query`, `limit` and `offset` do not restrict deletion. `delete_query`
still requires a clean writer.

`None` means another generation has been published. A regressed generation
or a changed segment list, storage guard or checkpoint at the same generation raises
`Corrupt`. Incompatible declarations raise `Invalid` at the same generation.
Both `None` and errors preserve all prior pending changes.

## Group writes and queries atomically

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

## Publication and cost

Success changes only the writer's buffer. `rollback` discards all pending
work. `commit_writer` checks the generation again, so a concurrent publication
can still make the commit stale. Reconsider the entire sequence against the
latest base before retrying.

Each [query step](../tallyho/ordered_delete.blood) puts temporary
in-memory upserts ahead of the pinned segments before resolving visibility.
Replacements can hide compact base rows through the same
[bitmap](execution.md#snapshot-and-scoring) used by readers. The visitor
skips IDs already staged for deletion. A reset skips mapping committed
segments but still checks the generation.

Each staged change credits the previous charge for that ID before
applying the [writer limits](../tallyho/writer.blood): `max_ids` and
`max_bytes` default to 100,000 IDs and 64 MiB and can be lower.
Exceeding either fails with `Limit`, even if a later step would free space.
Temporary segments, maps and the private writer copy used by `apply_ordered`
consume additional memory. Keep groups small when alternating writes with
many queries.
