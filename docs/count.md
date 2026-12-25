# Count matches and visit IDs

Use `count` for the total or `visit_ids` to consume borrowed IDs in segment
and row order. Both validate the query even on an empty index, ignore
pagination and skip scoring. A zero boost keeps matching rows. Neither
operation reads stored document bodies.

```blood
let query = tallyho.Query { clauses: [tallyho.Clause { field: "body", text: "red" }] }
let total = tallyho.count(index, query)?
let sample: Vec<str> = []
let visited = tallyho.visit_ids(index, query) { id =>
    sample.push(id.clone())
    sample.len() < 5
}?
```

Returning `false` stops the visit. `visited` includes the ID that stopped it.
Compaction can change the order. Use [search](query.md) for ranked results.

## Work per query

- With no clauses or filters, `count` returns the snapshot's live document
  count after planning. With just one exact tag filter, it counts matching
  ordinals and checks visibility where needed. On an all-live segment
  with one distinct value, the dictionary and ordinal count suffice.
  With [grouped tags or numeric ranges](query.md#global-filters), at most
  one exact `tags` entry and no `allowed_ids`, `count` can intersect
  [column masks](../tallyho/filters.blood) with visibility and count set
  bits. Other filter combinations and `visit_ids` check matching rows
  individually.
- A single required or optional clause without nodes can scan directly
  when it plans as `term` with one word. This includes raw terms and
  one-token phrases. A segment with no matching list contributes nothing.
  With exactly one list, both operations check visibility and filters
  only for its rows. [Block formats](blocks.md) decode up to 128
  frequency records at a time and skip position deltas. [Legacy v1](postings.md)
  materializes and validates the list's frequencies before the first callback.
- For flat queries with at least two clauses, both operations use up to
  three bits per row (rounded to 64-bit words) when every clause plans as
  a single-word `term`, `prefix`, `regex`, `fuzzy` or `fuzzy_prefix` without
  field variants. Matches across fields and spellings count once per clause.
  Required clauses intersect. With no required clauses, optional clauses
  form a union, or all rows qualify if every clause is prohibited.
  Both operations remove prohibited matches and apply visibility and filters.
  On an unfiltered segment with all rows live, `count` counts set bits directly.
- Other queries, including a single term with overlapping field lists, use
  the general matcher. The [nested match limit](nested-execution.md) applies
  to trees.

Both the bitmap path and the general matcher evaluate the entire segment
before its first callback. Expansion limits and posting checks still apply
to optional clauses even when required clauses determine membership.

The direct scans need no row-sized result array. Planning still uses memory
for the query and allowed IDs. For mapped v2 and later segments, the
reader checks the whole posting list's CRC32 before decoding its first block.
Even an immediate stop pays for that check. In-memory lists skip this CRC.
The [mapped length cache](execution.md) can supply position bounds, but
the collector still checks each posting in the decoded block before
visiting IDs. Dictionary frequencies include hidden rows.

Each decoded block undergoes row, frequency and last-position checks before
callbacks. Returning `false` on a direct scan skips decoding later blocks. All
paths skip later segments. If a later block fails, earlier callback effects
remain visible. Use `verify` for a full integrity check.
