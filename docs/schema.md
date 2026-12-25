# Typed documents and queries

Use a [typed index](typed-index.md) to enforce field declarations across
writes. For a schemaless batch, `typed_document` converts basic schemas to
ordinary documents and leaves schema consistency to the caller. It rejects
explicit [field capabilities](field-capabilities-design.md),
[text options](text-options.md) and
[registered JSON](typed-json-design.md). This example uses repeated tags.

```blood
let schema = tallyho.Schema { retain_source: true, fields: [
    tallyho.SchemaField { name: "title", kind: .Text, required: true },
    tallyho.SchemaField { name: "labels", kind: .Keyword, multiple: true },
    tallyho.SchemaField { name: "price", kind: .U64 },
    tallyho.SchemaField { name: "note", kind: .Text, indexed: false },
] }
let input = tallyho.TypedDocument { id: "book-7", stored: "shelf 4", fields: [
    tallyho.TypedField { name: "title", value: .Text("The red kite") },
    tallyho.TypedField { name: "labels", value: .Keyword("fiction") },
    tallyho.TypedField { name: "labels", value: .Keyword("children") },
    tallyho.TypedField { name: "price", value: .U64(950) },
    tallyho.TypedField { name: "note", value: .Text("Check binding") },
] }
let doc = tallyho.typed_document(schema, input)?
let index = tallyho.in_memory(tallyho.Batch { documents: [move doc] })?
defer tallyho.close(move index)
let price = tallyho.typed_range(schema, "price", .None, .Some(.U64(1000)), true, false)?
price.occur = "must"
price.boost = 0.0
let page = tallyho.search(index, tallyho.Query { clauses: [
    tallyho.typed_filter(schema, "labels", .Keyword("fiction"))?,
    move price,
] })?
let hit = tallyho.get(index, page.hits[0].id)?
let source = std.json.decode<tallyho.TypedDocument>(hit.stored)?
assert source.stored == "shelf 4"
```

## Field mappings

`SchemaField.kind` is a `FieldKind`. Supply the corresponding `TypedValue`
variant for each occurrence, including query bounds.

| Kind | Blood payload | Index representation |
| --- | --- | --- |
| `Text` | `str` | Text analyzed with the field override or batch default |
| `Keyword` | `str` | Literal, case-sensitive tag |
| `Facet` | `str` | Full tag path such as `/art/print` |
| `FacetEscaped` | `.Facet(str)` | [Encoded components](facet-collector.md#literal-components), e.g. `/art%2Fprint` for one component |
| `I64` | `i64` | Signed number |
| `U64` | `u64` | Signed number with the high bit flipped |
| `F64` | `f64` | Signed key: magnitude bits with the input sign; both zeros map to zero |
| `Bool` | `bool` | `false` = 0, `true` = 1 |
| `Date` | `i64` | UTC Unix milliseconds |
| `Ip` | `str` | `4` or `6` followed by lowercase hex of network-order octets |
| `Bytes` | `Vec<u8>` | Lowercase hex tag, two digits per byte |
| `Json` | `str` | One JSON object; [indexed predicates](typed-json-design.md) and [fast reads](json-fast.md) by path |

Use `date_value("2025-01-02T03:04:05+01:00")?` to construct a `Date`.
It uses `std.time.parse_rfc3339`, requires an offset, and rounds down to
the containing millisecond. Parsing is limited to the standard library's
signed nanosecond timestamp range. `.Date(ms)` accepts the full `i64` range.

Unsigned and finite floating-point keys preserve numeric order for ranges,
sorting and tie breaking. Decay uses the encoded key. For arithmetic in the declared
type, use schema-aware aggregations or decode values with
[typed fast fields](fast-fields.md).
IPv4 sorts before IPv6; mapped IPv6 remains IPv6. Byte ranges use
lexicographic order. Facets require a leading slash and nonempty components.
An exact query matches the full path. Use [facet aggregation](analytics.md)
to group descendants by direct child.

## Validation and retrieval

`validate_schema(schema)?` checks declarations. `typed_document` and the
query helpers also check the schema. `Error.Invalid` covers duplicate or
invalid names, unknown fields, wrong variants, nonfinite floats, invalid IPs
and facets, and empty document IDs. Names match `[a-zA-Z_][a-zA-Z_0-9]*`.
Fields default to optional, single-valued and indexed. `required: true`
requires at least one occurrence. Every kind accepts
`multiple: true`, including stored-only fields. Repeat the name in
`TypedDocument.fields` once per value. Omit an optional field for no values.

Use `in_memory_typed`, `commit_typed` or a typed writer for repeated
numbers and [repeated text](repeated-text.md). Ordinary batches reject
duplicate number and text names. A range matches when one occurrence
satisfies both bounds.

By default, indexed fields are stored, and all indexed kinds except
`Text` and `Json` are fast. With both options omitted, `indexed: false`
requires `retain_source: true`. To keep one field for retrieval alone,
set `indexed: false, stored: .Some(true)`. To sort on a hidden number,
set `indexed: false, fast: .Some(true)` with retention off.

On indexed `Text`, [choose posting detail and length normalization](text-options.md)
with `index_option` (default `"position"`) and `fieldnorms` (default `true`).
Explicit settings require a typed write, even for these defaults.

On a `Json` field, `fast: .Some(true)` selects format 11 for the index.
Use `fast_json` to read scalar values even when `indexed: false`. Only
indexed JSON fields accept an analyzer override.

`retain_source: true` preserves every field and rejects `stored: .Some(false)`.
Only the schemaless conversion and typed formats through 8 expose that
source as JSON in `get(...).stored`. Formats 9–11 return the application
string there. See [retrieval](typed-index.md#retrieval) for the differences
between `get`, `headers` and `get_typed`.

`Schema`, `SchemaField`, `FieldKind`, `TypedDocument`, `TypedField` and
`TypedValue` derive `std.Json`. For example, a declaration can be
`{"name":"price","kind":"U64"}` and its input field
`{"name":"price","value":{"U64":{"value":950}}}`. Use a JSON reader that
preserves 64-bit integers. Decode errors are `std.json.Bad`.

`Error.Limit` covers more than 1,024 declarations, names over 1,024 bytes,
more than 65,536 field occurrences, or exceeding the 16 MiB
document limit. Indexed or fast non-text tag keys and
query terms have a 65,536-byte limit after conversion (32,768 raw bytes for
`Bytes`). Batch, analyzer and query limits still apply.

## Query helpers

These helpers require indexed fields. For `Json`, use the
[path helpers](typed-json-design.md#paths-and-predicates). For example,
`typed_json_scored_term(schema, "meta", ["name"], "fox")?` ranks matches
by BM25. [`typed_json_term`](json-lexical.md) matches the same documents
and contributes 1 per matching document before boosts.

- `typed_clause(schema, name, value)?` returns a `term` for text, a `tag`
  for a literal key, or an inclusive `number_range` with equal endpoints.
  The analyzer must produce one term at query time.
- `typed_filter(schema, name, value)?` requires an indexed non-text field
  and returns an exact clause with `occur: "must"` and `boost: 0.0`.
- `typed_range(schema, name, lower, upper, include_lower, include_upper)?`
  accepts `Option<TypedValue>` bounds. Use
  `.None` for an open end. Reversed numeric and tag bounds fail with `Error.Invalid`.
  The result is a `tag_range`, `number_range` or [analyzed text range](typed-parse.md#text-ranges).
  Text bounds are analyzed at query time.

Clauses and ranges use ordinary `Clause` defaults (`should`, boost 1).
Set occurrence and boost before adding them to a query as needed.
