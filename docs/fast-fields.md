# Read fast fields

Use a hit's stable ID with the same `Index` that produced the hit. Fast fields
read columns and row metadata without fetching stored documents. A reload
can change which document an ID refers to.

```blood
let price = tallyho.fast_number(index, hit.id, "price")?
let labels = tallyho.fast_values(index, hit.id, .Keyword("label"))?
let amounts = tallyho.fast_values(index, hit.id, .Typed("amount"))?
```

`fast_number` returns the first sortable key as `Option<i64>`.
`fast_values` returns an owned `Vec<TypedValue>`. Both fail with
`Error.Missing` for an unknown or deleted ID.
A live document without the field returns `.None` or `[]`. An empty
keyword returns `[.Keyword("")]`. The column format has no separate marker
for an explicitly empty list.

Choose a `FastField` for `fast_values`, `visit_fast` and `fast_stats`:

- `.Number(name)` returns all `.I64` sortable keys in input order,
  including duplicates. For `[7, 2, 7]`, `fast_number` returns `.Some(7)`.
  Repeated numbers require a typed field with `multiple: true`.
- `.Keyword(name)` returns distinct raw tags in first-occurrence order.
  For example, `["b", "", "b", "a"]` gives `["b", "", "a"]`.
- `.Typed(name)` resolves an indexed field in the snapshot's schema and
  decodes its keys as [typed values](typed-index.md). A scan resolves the
  field once. Numeric fields, `Ip` and `Bytes` preserve input order
  and duplicates with `multiple: true`. Equivalent IP spellings return the
  same canonical address once per occurrence. Floating-point zeros decode
  as positive zero. `Keyword` and `Facet` keep the first occurrence of each key.

For repeated typed `Ip` and `Bytes` fields, fast reads scan the row's tags
to recover every occurrence. Tag filters and terms aggregations still use
the distinct keys in the tag column. Each document contributes at most once
to a given term.

Raw selectors treat an absent column of the requested kind as missing.
Typed selection requires a schema and rejects unknown, text and stored-only
fields with `Error.Invalid`. Field names follow the index naming rules.
Invalid names fail with `Error.Invalid`; names over 65,536 bytes fail with
`Error.Limit`.

A numeric range matches when one value satisfies both inclusive bounds.
For example, `[2, 7]` misses the range `3..=6`. Separate predicates can
match different values.

## Sort repeated values

`Query.sort` selects the minimum number for ascending order and the
maximum for descending order. Numeric tie breaks and decay use the maximum.
With `search_sorted`, each numeric `SortKey` can override the selection:

| `mode` | Selected key for `[7, 2, 9]` |
| --- | --- |
| `""` (default) | 2 ascending, 9 descending |
| `"first"` | 7 |
| `"min"` | 2 |
| `"max"` | 9 |

`ascending` controls the order of the selected keys. Keyword sorts use
the smallest tag ascending and largest descending. Only numeric keys
accept a nonempty `mode`. Missing numbers and tags come last unless
`missing_first: true`. Remaining ties use ascending document ID.

## Visit matching documents

```blood
let ids: Vec<str> = []
let visited = tallyho.visit_fast(index, query, .Keyword("label")) { id, values =>
    if values.is_empty() { ids.push(id.clone()) }
    ids.len() < 10
}?
```

Like `visit_ids`, this visits live matches in segment and row order, including
documents without the field. Sorting, offset and limit do not change the
visit. Compaction can change the order. The callback borrows the ID and a
reused vector; clone what you keep. Return `false` to stop. The count includes
the last callback. A later error can leave earlier callbacks already applied.

`Query {}` scans all live IDs. ID, range and tag filters run directly against
live rows. Queries with clauses or nodes also use the search matcher and can
read postings. The visitor holds one document's values at a time; the matcher
can also allocate state for a segment.

## Inspect a whole snapshot

`fast_stats(index, field)` scans live column entries and returns `FastStats`:

- `documents` counts all live IDs. `missing` counts those without a value.
- `count` sums the lengths returned by `fast_values`, including repeated
  numbers, IP addresses and byte strings. `max_per_document` is the largest
  such length, or zero for an empty column.
- `cardinality` counts distinct keys across all live documents.
- `min` and `max` are optional `TypedValue` bounds. Numbers use sortable key
  order and tags use UTF-8 byte order. Typed bounds are decoded after comparison.
  Both are `.None` when there are no values.

Exact cardinality uses temporary sets of distinct keys. Statistics fail with
`Error.Limit` above 100,000 distinct keys or 16 MiB of distinct tag bytes.
These budgets apply only to statistics. Fast reads do not check stored
record checksums; use `verify` for a full integrity check.
