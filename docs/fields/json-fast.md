# Read and summarize fast JSON paths

Set `fast: true` on a `Json` field to read, [filter](#range-queries-on-fast-json-fields)
and aggregate scalar values by path. The reader uses the live document’s
row projection, so it works with `stored: false` and with either setting of `indexed`. This declaration
selects [format 11](../storage/format.md) for the whole index. Other JSON fields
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
[`JsonFastValues`](../../tallyho/json/json_fast.blood) with two booleans and a
`Vec<TypedValue>`. In Blood, set `fast: .Some(true)` on the `SchemaField`.

The example uses a fast-only field. It keeps decoded strings with empty
token lists and zero position extents and accepts no analyzer override.
Enable `indexed` to share one projection with [path predicates](json-fields.md#registered-json-fields).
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
fields. [Missing buckets](../aggregation/selections.md#missing-fields) accept either kind of root. Inspect
`present` for a specific path. Ordinary `exists`, `fast_values` and
`fast_stats` with `.Typed("meta")`, and plain `multi_terms` fields reject JSON.

## Range queries on fast JSON fields

Both range helpers return a `Clause` for queries, aggregation filters and
deletes. They work even with `indexed: false` and `stored: .Some(false)`.

```blood
let affordable = tallyho.typed_json_fast_number_range_with_options(schema, "meta", ["price"],
    .Some(.U64(10)), .Some(.F64(12.5)), tallyho.RangeOptions { include_upper: false })?
let enabled = tallyho.typed_json_fast_range_with_options(schema, "meta", ["enabled"],
    .Some(.Bool(true)), .None)?
```

The first clause matches `10`, `10.0` and `12.25`. It skips `12.5`,
`"10"`, nulls and missing values. An array such as `[8, 15]` misses:
one value at the exact path must satisfy both bounds. Multiple matches
score once. Supply at least one [path component](#selecting-values).

- `typed_json_fast_range` (`JsonPredicate.FastRange`) requires endpoints
  in one domain: `.I64`, `.U64`, finite `.F64`, `.Bool` (`false < true`) or
  `.Date` (Unix milliseconds with [date inference](json-compatibility.md)).
  Integers that fit both integer domains appear in both. A floating-point
  value such as `10.0` only appears in the floating-point domain.
- `typed_json_fast_number_range` (`JsonPredicate.FastNumberRange`) accepts
  mixed numeric endpoints and compares [numbers](json-fields.md#search-across-json-number-types) across
  domains without rounding integers to binary64. It skips Booleans and dates.

The last two arguments include or exclude the lower and upper endpoints,
respectively. Use `.None` for an open side. Missing both endpoints or
reversing them is invalid. Planning also checks direct predicates on an
empty index. The queries scan existing scalar projections under the JSON
work budget. They require no rebuild. `typed_json_range`,
`typed_json_number_range` and the existing range parser still require
indexed access.

### Tantivy Python 0.26.2 comparison

With `add_json_field("meta", fast=True)`, `Index.parse_query` accepted
`meta.x:{1 TO 3}`. It matched `2`, `2.0` and `2.5`, skipping `[1, 3]`,
`"2"`, null and Booleans. With `fast=False`, search rejected the JSON
range. The binding rejected `indexed=False` on `add_json_field`, so this
probe could not isolate an unindexed field.

`Query.range_query` rejected `meta.x` as an unknown field for integer and
float types and rejected JSON and Boolean field types. Searching the
parsed `meta.x:[true TO true]` also failed. The probe establishes only
the numeric parser behavior above.

## Aggregate an exact path

Set `Level.json` to a `JsonFastField` and leave `Level.field` empty.
Run this against the [example index](#read-by-document-id):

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
| `I64`, `U64`, `F64` | Numeric `terms`, `range`, `histogram`, `numeric_cardinality` and [numeric metrics](../aggregation/overview.md#terminal-metrics) |

Use at least one key. `[""]` selects the empty member name. The root
`[]` has no scalars and is invalid for aggregation. A `terms` level with
`missing` substitutes its key once when the document has no value in the
selected domain. A null alongside a matching value adds nothing.
Each term counts a document once across all arrays and root objects.
Range and histogram levels also count once by default; `count_values: true`
passes the entire row to each child once per matching occurrence.
Use `interval_f64` for a floating-point histogram.

The selector works in [linear aggregations](../aggregation/overview.md), named trees,
nested filter and missing buckets, and [multi-collect](../aggregation/multi-collect.md).
It requires a registered fast JSON field, even when the query matches
nothing. It cannot replace a field list on `multi_terms` or `top_hits`,
or the selection itself on `filter`, `filters` or `missing`.
All levels, siblings, predicates and filter queries in one collection
share the JSON work budget below and the [aggregation limits](../aggregation/overview.md#limits).
Reduction checks the field, exact key sequence and domain, even for empty
shards, and charges the total JSON work already spent on the shards.

## Stream live matches

Use the same [selector](../../tallyho/json/json_fast.blood) for streaming and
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

[`fast_json_stats`](../../tallyho/json/json_fast.blood) covers all live
documents in the snapshot. Its `JsonFastStats` result has two document
counts and a nested [`FastStats`](../../tallyho/fields/fast_fields.blood):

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

Each scan shares [10 million JSON work units](json-fields.md#limits)
across segments, JSON predicates, row and path lookups, and selected
values. Each selected scalar costs one unit plus the decoded UTF-8 byte length
for text, including repeated strings. Statistics allow up to 100,000
distinct values. Exceeding either bound fails with `Limit`. Earlier
callbacks may already have run when a scan fails.
