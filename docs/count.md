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
  count after planning. `visit_ids` scans rows. With filters, both scan rows
  and check the live mask, allowed IDs, tags and numeric ranges.
- A single positive exact clause (including a one-token phrase) uses
  the reader's analyzer unless the term is raw. When the dictionary
  finds one posting list in a segment, both
  operations check filters only for its rows. Current formats decode up to
  128 frequency records at a time and skip position streams. Legacy v1
  materializes and validates the list's frequencies before the first callback.
- If the term occurs in several fields, the general matcher deduplicates
  rows in that segment. Nested queries, exclusions and other complex
  clauses also use the general matcher, which evaluates the whole segment
  before its first callback. The [nested match limit](collectors.md) applies.

The direct scans need no row-sized result array. Planning still uses memory
for the query and allowed IDs. For mapped v2 and later segments, the
reader checks the whole posting list's CRC32 before decoding its first block.
Even an immediate stop pays for that check. In-memory lists skip this CRC.

Each decoded block undergoes row, frequency and last-position checks before
callbacks. Returning `false` on a direct scan skips decoding later blocks. All
paths skip later segments. If a later block fails, earlier callback effects
remain visible. Use `verify` for a full integrity check.
