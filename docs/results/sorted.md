# Sort search results by multiple keys

Ordinary `search`, `collapse` and cursors from `pages` compare these keys in order:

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
| `json` | `""` | Scalar values selected by `json` |
| `score` | `""` | Query score after decay |
| `id` | `""` | Stable document ID in byte order |

For a numeric field, keyword or JSON path with several values, `mode` selects the comparison key.
The default (`""`) uses the minimum ascending and the maximum descending.
Set `mode: "min"`, `"max"` or `"first"` to use the smallest, largest or first
fast value in either direction. For example, with `[2, 0, 4]`, `"first"`
sorts by 2. Unknown modes and nonempty modes on other key kinds return
`Error.Invalid`, even on an empty index.

For keywords and fast text, `first` follows the original field order.
For example, `["z", "a", "z"]` sorts by `"z"` in either direction when
you choose `first`, and by `"a"` with `min`. An empty string counts as a
value. Missing fields sort last in either direction unless you set
`missing_first: true`. If both rows lack the field, the next key decides.
`score` and `id` are always present and reject `missing_first: true`.

Leave `Query.sort`, `Query.ascending` and `Query.tie_break` at their
defaults. To reproduce a descending `Query.sort` with a numeric
`Query.tie_break`, list the numeric sort field, `score`, then the numeric
tie field. Conflicting options, invalid keys and empty lists return
`Error.Invalid`. More than eight keys return `Error.Limit`.

## Sort by a JSON path

To show the cheapest offers first, sort by the lowest unsigned price
in each document. Break ties by score, then ID:

```blood
let price = tallyho.JsonFastField { field: "meta", keys: ["offers", "price"], kind: .U64 }
let keys: Vec<tallyho.SortKey> = [
    tallyho.SortKey { field: "", kind: "json", json: .Some(move price), ascending: true },
    tallyho.SortKey { field: "", kind: "score" },
]
let page = tallyho.search_sorted(index, query, keys)?
```

The selector requires a [fast JSON field](../fields/json-fast.md) in format 11.
It works with `indexed: false` and `stored: false`. Use literal member
names in `keys`; arrays add no path component. The object root (`[]`)
is invalid. Only `kind: "json"` accepts the `json` selector.

Choose one scalar type: `.Text` compares decoded UTF-8 bytes, `.Bool`
orders false before true ascending, and `.I64` and `.U64` select integers
in their respective ranges. `.F64` selects numbers written with a fraction
or exponent. `"first"` takes the first value of that type in source order
across arrays, duplicate members and repeated roots. An empty string is
a value. A path with no value of the selected type sorts as missing,
including absent paths, nulls and empty containers.

## Page through a custom order

Use `sorted_pages` to keep one reader, query and key list across pages.
Set `offset` to zero and `limit` to the page size.

```blood
let cursor = tallyho.sorted_pages(move index, query, keys)
defer tallyho.close(tallyho.into_index(move cursor))
loop {
    let page = tallyho.search_after(mut cursor)?
    if page.hits.is_empty() { break }
    // Process page.hits here.
}
```

The first call validates the query and keys. Each successful call advances
past the last hit, including the ID tie-break. A failed call
leaves the cursor in place. Later commits do not change the generation,
total or order. Use `cursor_index(cursor)` for lookups on that snapshot.

Each page rescans all matches with a fresh JSON work budget. The cursor
retains one boundary row and its JSON keys between scans. After the last
page, or with a zero limit, calls return empty `hits` with the full total.

## Collection and limits

The collector visits live matches with the usual query filters and keeps
at most `offset + limit` row addresses and scores, capped by the live
document count. It also uses the query scorer's per-segment scratch space.
For each JSON key it saves one number, string address or missing marker
per retained row and one for the candidate. Field, path and value scans
share the query's [10 million JSON work units](../fields/json-fields.md#limits).
Exhausting that budget returns `Error.Limit`.
`Page.total` counts all matches before pagination, including when `limit`
is zero. A zero limit or offset at least the live count skips scoring.
The default offset is 0 and the default limit is 10.
