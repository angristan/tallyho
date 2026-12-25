# Compact typed sets

Use `compact_sets: true` when a typed `IN` list should count as one clause.
Both [typed parsers](typed-parse.md) accept this option. The default still
expands each non-text member into an exact clause under a constant-score
union, so existing queries keep their structure and limits.

```blood
let options = tallyho.ParseOptions { compact_sets: true }
let query = tallyho.parse_typed(schema, "price:IN [500 750 1000]", options)?
```

For an indexed `I64` field, you can build the same clause directly:

```blood
let prices = tallyho.typed_set(schema, "price", [.I64(500), .I64(750), .I64(1000)])?
let query = tallyho.Query { clauses: [move prices] }
```

A document matches if any field value equals any member. A missing field
doesn't match. The score starts at 1 even when several values match or
members repeat. Field, operand and group boosts each apply once. For a
required filter in a flat query, set `occur` to `"must"` and `boost` to `0.0`.
A compact set alone needs no Boolean nodes. Explanations show one clause,
and set members produce no text highlights.

## Values and limits

`typed_set` checks the field and encodes each value with the same rules as
`typed_clause`. Text fields keep their existing `term_set` parser behavior.
`typed_set` rejects text, JSON, unindexed fields and mismatched value types.

| Field kinds | Raw clause kind | Encoded members |
| --- | --- | --- |
| `Keyword`, `Facet`, `FacetEscaped`, `Ip`, `Bytes` | `tag_set` | `terms` contains exact string keys |
| `I64`, `U64`, `F64`, `Bool`, `Date` | `number_set` | `numbers` contains signed 64-bit index keys |

Use `typed_set` for application values. Raw clauses expect index keys,
including the sign-bit transform for `U64` and the sortable encoding for
`F64`. JSON omits `numbers` when empty.

Each compact set accepts 1–1,024 members before deduplication. Encoded
tag keys may total up to 65,536 bytes per set. Quoted empty strings are
valid `Keyword` and `Bytes` members. The parser still limits input to
65,536 bytes and the query to 256 clauses. Separate members with whitespace.

Strict parsing rejects a malformed member. Lenient parsing drops the
entire operand and reports its starting byte offset. Resource limits
fail both parsers.
