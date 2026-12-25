# Read and summarize fast JSON paths

Set `fast: true` on a `Json` field to read scalar values by path. The
reader uses the live document’s row projection, so it works with
`stored: false` and with either setting of `indexed`. This declaration
selects [format 11](format-v3.md) for the whole index. Other JSON fields
still need their own `fast: true` to support this read.

## Read by document ID

```sh
th commit-typed index <<'JSON'
{"schema":{"fields":[{"name":"meta","kind":"Json","fast":true,"stored":false,"indexed":false}]},
 "documents":[{"id":"a","fields":[{"name":"meta","value":{"Json":{"value":"{\"price\":[7,null,7]}"}}}]}]}
JSON
echo '{"id":"a","field":"meta","keys":["price"],"kind":"U64"}' | th fast-json index
```

All four request fields are required. The result is:

```json
{"present":true,"has_null":true,"values":[{"U64":{"value":7}},{"U64":{"value":7}}]}
```

The equivalent Blood call is
`fast_json(index, "a", "meta", ["price"], .U64)?`. It returns
[`JsonFastValues`](../tallyho/json_fast.blood) with two booleans and a
`Vec<TypedValue>`. In Blood, set `fast: .Some(true)` on the `SchemaField`.

The example uses a fast-only field. It keeps decoded strings with empty
token lists and zero position extents and accepts no analyzer override.
Enable `indexed` to share one projection with [path predicates](typed-json-design.md).
`fast_json` still returns the original decoded strings. Both modes keep
the source object for replay even when `get` and `get_typed` omit it.

## Selecting values

By default each key is a literal object member name. `["a.b"]`, `["a","b"]` and
`[""]` are distinct paths. Arrays add no path component. Values keep
source order and duplicates across arrays, repeated keys and multiple
root objects. Choose one `FieldKind` per read:

- `Text` returns decoded strings, including empty strings, before analysis.
- `I64` and `U64` each return integers in their respective ranges.
  Nonnegative integers through `i64.MAX` appear in both.
- `F64` returns numbers written with a fraction or exponent.
- `Bool` returns booleans.
- With [date inference](json-compatibility.md), `Date` returns inferred
  timestamps as UTC milliseconds. These values leave the `Text` domain.
  The same schema options can expand dotted keys during indexing.

## Presence and errors

`present` reports whether the path occurred, even for an empty container,
a null or a value of another kind. `has_null` reports whether any occurrence
at that path was null. Both flags are independent of `kind`. A missing
field or path gives two false flags and an empty vector. A missing or
deleted document ID fails with `Missing`.

Use `keys: []` for the root. JSON roots are objects, so the result always
has an empty vector and `has_null: false`. Even `{}` satisfies a required
field and matches `typed_fast_exists(schema, "meta")`.

An unknown field, a field without fast JSON access or an unsupported
kind fails with `Invalid`. Paths have the same limits as indexed JSON
queries: 32 keys and 1,024 encoded bytes (one separator plus two bytes
per UTF-8 byte of each key). Exceeding either limit fails with `Limit`.

`typed_fast_exists` builds a `fast_exists` clause. For indexed roots use
`typed_json_exists(schema, "meta", [])` or `meta:*`; both reject fast-only
fields. [Missing buckets](missing.md) accept either kind of root. Inspect
`present` for a specific path. Ordinary `exists`, `fast_values` and
`fast_stats` with `.Typed("meta")`, and plain `multi_terms` fields reject JSON.

## Aggregate an exact path

Set `Level.json` to a `JsonFastField` and leave `Level.field` empty.
For example, run this against the index above:

```sh
th aggregate-tree index <<'JSON'
{"tree":{"specs":[
  {"name":"prices","level":{"kind":"terms","json":{"field":"meta","keys":["price"],"kind":"U64"}}},
  {"name":"totals","level":{"kind":"stats","json":{"field":"meta","keys":["price"],"kind":"U64"}}}
]}}
JSON
```

The bucket `["prices","7"]` counts one document. The metric
`["totals","meta"]` counts two values and reports `sum: 14`. A metric's
last path component is the registered field name. Use separate spec names
to distinguish multiple paths on that field.

| Selected values | Supported levels |
| --- | --- |
| `Text` | `terms` on complete decoded strings, `cardinality`, `value_count` |
| `Bool` | `terms`, `numeric_cardinality`, `count`, `value_count` |
| `Date` | Same as `I64`, plus `date_histogram` |
| `I64`, `U64`, `F64` | Numeric `terms`, `range`, `histogram`, `numeric_cardinality` and [numeric metrics](analytics.md#terminal-metrics) |

Use at least one key. `[""]` selects the empty member name. The root
`[]` has no scalars and is invalid for aggregation. A `terms` level with
`missing` substitutes its key once when the document has no value in the
selected domain. A null alongside a matching value adds nothing.
Each term counts a document once across all arrays and root objects.
Range and histogram levels also count once by default; `count_values: true`
passes the entire row to each child once per matching occurrence.
Use `interval_f64` for a floating-point histogram.

The selector works in [linear aggregations](analytics.md), named trees,
nested filter and missing buckets, and [multi-collect](multi-collect.md).
It requires a registered fast JSON field, even when the query matches
nothing. It cannot replace a field list on `multi_terms` or `top_hits`,
or the selection itself on `filter`, `filters` or `missing`.
All levels, siblings, predicates and filter queries in one collection
share the JSON work budget below and the [aggregation limits](analytics.md#limits).
Reduction checks the field, exact key sequence and domain, even for empty
shards, and charges the total JSON work already spent on the shards.

## Stream live matches

Use the same [selector](../tallyho/json_fast.blood) for streaming and
statistics. The three fields are required, including `kind` for root reads.

```blood
let price = JsonFastField { field: "meta", keys: ["price"], kind: .U64 }
let ids: Vec<str> = []
let visited = visit_fast_json(index, Query {}, price) { id, row =>
    if row.has_null { ids.push(id.clone()) }
    ids.len() < 10
}?
let stats = fast_json_stats(index, price)?
```

`visit_fast_json` calls `visit(id, row)` once per live match in snapshot
order, including matches where the path is absent. Each row is the same
`JsonFastValues` that a read by ID would return. Query filters apply;
sorting, offset and limit do not change the scan. Return `false` to stop.
The callback borrows the ID and row; clone anything you keep. The scan
holds one row of values at a time, and query matching can allocate state
for a segment. The returned `u64` counts callbacks, including the last one.
Zero matches give zero callbacks. Invalid selectors fail even when no
documents match.

## Summarize the snapshot

[`fast_json_stats`](../tallyho/json_fast_collect.blood) covers all live
documents in the snapshot. Its `JsonFastStats` result has two document
counts and a nested [`FastStats`](../tallyho/fast_fields.blood):

| Field | Meaning |
| --- | --- |
| `present` | Documents where the path occurs, including empty containers and nulls |
| `has_null` | Documents with at least one null at the path, even alongside scalar values |
| `values.documents` | All live documents |
| `values.missing` | Documents with no values of the requested kind, including absent paths |
| `values.count` | Selected scalar occurrences, including duplicates |
| `values.cardinality` | Distinct selected values across all documents |
| `values.max_per_document` | Largest number of selected occurrences in one document, or zero |
| `values.min`, `values.max` | Typed extrema, both absent when the count is zero |

For the single document above, `present` and `has_null` are both 1.
The two sevens give `count: 2`, `cardinality: 1` and `missing: 0`.
Switching to `Text` leaves both path counts unchanged and gives
`count: 0` and `missing: 1`. Subtract `present` from `values.documents`
to count absent paths. Text uses decoded UTF-8 byte order; numbers use
numeric order and booleans sort false first.

Each scan shares [10 million JSON work units](typed-json-design.md#limits)
across segments, JSON predicates, row and path lookups, and selected
values. Each selected scalar costs one unit plus the decoded UTF-8 byte length
for text, including repeated strings. Statistics allow up to 100,000
distinct values. Exceeding either bound fails with `Limit`. Earlier
callbacks may already have run when a scan fails.
