# Query fast-field presence

Use `typed_fast_exists` to match documents with at least one value in a
[fast field](fast-fields.md). For example, a rank can be fast-only:

```blood
let schema = tallyho.Schema { fields: [
    tallyho.SchemaField { name: "rank", kind: .I64, indexed: false, fast: .Some(true) },
] }
let ranked = tallyho.typed_fast_exists(schema, "rank")?
let query = tallyho.Query { clauses: [ranked] }
let total = tallyho.count(index, query)?
```

Zero, false, empty text and empty keywords all count as present. A repeated
field matches once per document. A missing field or a list with no values
doesn't match. The query adds no highlights to snippets.

For a [fast JSON field](json-fast.md), `typed_fast_exists(schema, "meta")`
checks the root count in the row projection. Even `{}` matches. To check a
path in one document, read `present` from `fast_json`.

## Match JSON scalars

Use `typed_json_fast_exists(schema, "meta", ["p"], false)?` to find a
string, number or Boolean at exactly `["p"]`. Pass `true` for `subpaths`
to include descendants. Both work with `indexed: false`. Arrays add no
path components. Nulls and empty containers contribute no scalars.

With [extended operators](parse-operators.md) enabled:

| Query | Matches |
| --- | --- |
| `meta:FAST_EXISTS(["p"])` | `{"p":[null,false]}` or `{"p":0}` |
| `meta:FAST_EXISTS(["p"], true)` | Both examples above and `{"p":{"x":""}}`. Keys `"pa"` and `"p.x"` are separate siblings. |
| `meta:FAST_EXISTS([], true)` | Any scalar anywhere in the object |
| `meta:FAST_EXISTS([])` | Nothing: the object root itself cannot be a scalar |

For structural presence, indexed `meta:["p"]@exists` also matches
`{"p":null}`. See the [synthetic cases](../tallyho/json_fast_exists_tests.blood)
for repeated objects, literal dots and empty keys.

## Field validation

The rank example produces `Clause { kind: "fast_exists", field: "rank" }`.
Query planning checks the index schema again, including on older
indexes. Schemaless indexes, unknown fields and fields without fast access
return `Error.Invalid`. Indexed fields other than `Text` and `Json` default to
fast access. Both `Text` and `Json` require `fast: .Some(true)`.

Use `typed_fast_exists` for fast-only fields. The query `meta:*` requires
indexed JSON and tests root existence. For other indexed kinds, `field:*`
still produces an ordinary `exists` clause.
