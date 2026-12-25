# Typed documents and queries

Use a [typed index](typed-index.md) to enforce field declarations across
writes. For schemaless indexes, `typed_document` and the query helpers
convert values to ordinary `Document` and `Clause` objects. These conversions
leave schema consistency to the caller. This example uses repeated tags.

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
| `Text` | `str` | Text analyzed with the batch analyzer |
| `Keyword` | `str` | Literal, case-sensitive tag |
| `Facet` | `str` | Full tag path such as `/art/print` |
| `I64` | `i64` | Signed number |
| `U64` | `u64` | Signed number with the high bit flipped |
| `F64` | `f64` | Signed key: magnitude bits with the input sign; both zeros map to zero |
| `Bool` | `bool` | `false` = 0, `true` = 1 |
| `Date` | `i64` | UTC Unix milliseconds |
| `Ip` | `str` | `4` or `6` followed by lowercase hex of network-order octets |
| `Bytes` | `Vec<u8>` | Lowercase hex tag, two digits per byte |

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
requires at least one occurrence. Every kind except `Text` accepts
`multiple: true`, including stored-only fields. Repeat the name in
`TypedDocument.fields` once per value. Omit an optional field for no values.

Repeated numeric keys (`I64`, `U64`, `F64`, `Bool`, `Date`) require a
registered schema. An ordinary batch or writer rejects duplicate number
names even after conversion with `typed_document`. Use `in_memory_typed`,
`commit_typed` or a typed writer. A range matches when one occurrence
satisfies both bounds.

By default `Document.stored` contains `TypedDocument.stored` unchanged
(the default is `""`). With `retain_source: true`, it contains the entire
typed input as JSON, including the payload and original IP spelling.
This duplicates indexed values in storage. `indexed: false` requires
retention and keeps that field out of text, tags and numbers. Anyone who
can retrieve the document can still read it.

`Schema`, `SchemaField`, `FieldKind`, `TypedDocument`, `TypedField` and
`TypedValue` derive `std.Json`. For example, a declaration can be
`{"name":"price","kind":"U64"}` and its input field
`{"name":"price","value":{"U64":{"value":950}}}`. Use a JSON reader that
preserves 64-bit integers. Decode errors are `std.json.Bad`.

`Error.Limit` covers more than 1,024 declarations, names over 1,024 bytes,
more than 65,536 field occurrences, or more than 16 MiB of JSON for either
the typed input or converted document, including escapes. Indexed tags and
query terms have a 65,536-byte limit after conversion (32,768 raw bytes for
`Bytes`). Batch, analyzer and query limits still apply.

## Query helpers

- `typed_clause(schema, name, value)?` returns a `term` for text, a `tag`
  for a literal key, or an inclusive `number_range` with equal endpoints.
  The analyzer must produce one term at query time.
- `typed_filter(schema, name, value)?` requires an indexed non-text field
  and returns an exact clause with `occur: "must"` and `boost: 0.0`.
- `typed_range(schema, name, lower, upper, include_lower, include_upper)?`
  accepts `Option<TypedValue>` bounds on indexed non-text fields. Use
  `.None` for an open end. Reversed bounds fail with `Error.Invalid`.
  The result is a `tag_range` or `number_range`.

Clauses and ranges use ordinary `Clause` defaults (`should`, boost 1).
Set occurrence and boost before adding them to a query as needed.
