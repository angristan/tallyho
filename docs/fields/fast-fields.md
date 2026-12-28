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

Use [`fast_field_values(index, "price", ids)`](../results/inspect.md#read-numeric-fast-fields-by-id)
to read the first numeric value for each live ID in caller order. It returns
`Vec<Option<TypedValue>>`, preserving duplicate IDs. A missing value gives
`.None`; a missing document fails the whole request with `Error.Missing`.
Typed reads decode signed and unsigned integers, floats, Booleans or dates.
Schemaless reads use `.I64`. A batch can include up to 100,000 IDs and
16 MiB of lookup keys, counting the field name once per ID.

On a typed index, `fast` defaults to true for indexed fields other than
`Text` and `Json`. Set `fast: .Some(true)` to read whole text strings or
to enable fast access on an unindexed field.
[`stored`](schema.md#field-capabilities) controls retrieval separately.

For [fast JSON](json-fast.md), use a path and scalar kind, for example
`fast_json(index, hit.id, "meta", ["price"], .U64)?`. The result keeps
duplicates in source order and reports path presence and nulls separately.
Both typed selectors reject `Json` in the operations below.

Choose a `FastField` for `fast_values`, `visit_fast`, `fast_complete` and `fast_stats`:

- `.Number(name)` returns all `.I64` sortable keys in input order,
  including duplicates. For `[7, 2, 7]`, `fast_number` returns `.Some(7)`.
  Repeated numbers require a typed field with `multiple: true`.
- `.Keyword(name)` returns distinct raw tags in first-occurrence order.
  For example, `["b", "", "b", "a"]` gives `["b", "", "a"]`.
- `.Typed(name)` resolves a fast field in the snapshot's schema and
  decodes its keys as [typed values](typed-index.md). A scan resolves the
  field once. Numeric fields, `Text`, `Ip`, `IpMapped` and `Bytes` preserve
  input order and duplicates with `multiple: true`. Equivalent IP spellings
  return the same canonical address once per occurrence. Floating-point zeros decode
  as positive zero. `Keyword`, `Facet` and `FacetEscaped` keep the first
  occurrence of each key. Both facet kinds return `.Facet` values.
- `.TypedOccurrences(name)` also preserves duplicate keyword and
  facet values in input order. For `["b", "", "b"]`, `count` is 3
  and `cardinality` is 2. This changes neither terms nor tuple buckets.
  When recovering repeated tags from row metadata, one call shares
  16,777,216 tag visits and 256 MiB of scanned names and matching
  values across segments. Exceeding either limit returns `Error.Limit`.

For repeated `Text`, `Ip`, `IpMapped` and `Bytes` fields, typed fast reads
scan the row's tags to recover every occurrence. For text values
`["Red", "", "Red"]`, `.Typed` returns all three original strings. `.Keyword` returns the two
distinct strings as keywords. Terms aggregations count each document once
per key. Raw tag filters require an indexed tag field and reject `Text`.

In formats 9–11, raw selectors reject unknown names, incompatible
kinds and disabled fast access with `Error.Invalid`. Earlier formats treat
an absent raw column as missing. Typed selection always requires a schema
and a declared fast field. Field names follow the index naming rules.
Invalid names fail with `Error.Invalid`; names over 65,536 bytes fail with
`Error.Limit`.

On an indexed numeric field, a [positive range](../search/syntax.md#global-filters)
matches when one value satisfies both inclusive bounds.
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

`fast_complete(index, field)?` checks presence without collecting values.
It returns `true` if every live document has at least one value, including
when there are no live documents. An empty keyword counts as present.

`visit_number_range(index, name, low, high, stop) { value => ... }?` visits
each live raw `i64` key in `low..=high` in storage order, including duplicates.
It uses the same fast field access as `fast_number`. Reversed bounds return
`Error.Invalid`. Return `false` from the callback to stop immediately.
The scan also checks `stop` (`std.sync.WaitFlag`) periodically.

`fast_stats(index, field)` scans live column entries and returns `FastStats`:

- `documents` counts all live IDs. `missing` counts those without a value.
- `count` sums the lengths returned by `fast_values`, including repeated
  numbers, typed text, IP addresses and byte strings. `max_per_document` is the largest
  such length, or zero for an empty column.
- `cardinality` counts distinct keys across all live documents.
- `min` and `max` are optional `TypedValue` bounds. Numbers use sortable key
  order and tags use UTF-8 byte order. Typed bounds are decoded after comparison.
  Both are `.None` when there are no values.

Exact cardinality uses temporary sets of distinct keys. Statistics fail with
`Error.Limit` above 100,000 distinct keys or 16 MiB of distinct tag bytes.
These budgets apply only to statistics. Fast reads do not check stored
record checksums; use `verify` for a full integrity check.
