# Sort search results by multiple keys

Ordinary `search`, `collapse` and `search_after` compare these keys in order:

1. Optional numeric `Query.sort`, descending by default. `ascending: true`
   requires a sort field. Use the maximum value descending and minimum ascending.
2. Score after decay, highest first.
3. Optional numeric `Query.tie_break`, largest value first.
4. Stable document ID in ascending byte order.

Missing numeric keys sort last in either direction. `Query {}` leaves both
numeric fields empty, so equal scores sort by ID.

## Custom order

Pass one to eight `SortKey` values to `search_sorted`. The first key has
priority. Each later key breaks ties, and stable document ID ascending
resolves any remaining ties.

```blood
let keys: Vec<tallyho.SortKey> = [
    tallyho.SortKey { field: "team", kind: "keyword", ascending: true },
    tallyho.SortKey { field: "", kind: "score" },
    tallyho.SortKey { field: "published" },
]
let page = tallyho.search_sorted(index, query, keys)?
```

This orders teams by UTF-8 byte sequence. Within each team, higher scores come
first. For equal scores, newer publication timestamps win. Every hit carries
its query score after decay, even if you leave `score` out of the list. In
that case the score has no effect on order. Ranked scans still reject a
nonfinite final score with `Error.Invalid`, even for an ID-only sort.

`SortKey` supports JSON. `field` is required. `kind` defaults to `"number"`,
and `ascending` and `missing_first` both default to `false`.

| `kind` | `field` | Comparison |
| --- | --- | --- |
| `number` | Numeric field name | Numeric fast key |
| `keyword` | Tag field name | UTF-8 bytes, case sensitive |
| `score` | `""` | Query score after decay |
| `id` | `""` | Stable document ID in byte order |

For a numeric field with several values, `mode` selects the comparison key.
The default (`""`) uses the minimum ascending and the maximum descending.
Set `mode: "min"`, `"max"` or `"first"` to use the smallest, largest or first
fast value in either direction. For example, with `[2, 0, 4]`, `"first"`
sorts by 2. Unknown modes and nonempty modes on other key kinds return
`Error.Invalid`, even on an empty index.

For a keyword with several values, ascending order uses the smallest
value and descending order uses the largest. An empty string counts as a
value. Missing fields sort last in either direction unless you set
`missing_first: true`. If both rows lack the field, the next key decides.
`score` and `id` are always present and reject `missing_first: true`.

Leave `Query.sort`, `Query.ascending` and `Query.tie_break` at their
defaults. To reproduce a descending `Query.sort` with a numeric
`Query.tie_break`, list the numeric sort field, `score`, then the numeric
tie field. Conflicting options, invalid keys and empty lists return
`Error.Invalid`. More than eight keys return `Error.Limit`.

The collector visits live matches with the usual query filters and keeps
at most `offset + limit` row addresses and scores, capped by the live
document count. It also uses the query scorer's per-segment scratch space.
`Page.total` counts all matches before pagination, including when `limit`
is zero. A zero limit or offset at least the live count skips scoring.
The default offset is 0 and the default limit is 10.
