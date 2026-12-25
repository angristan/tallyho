# Numeric terms

Use a `terms` level to group matching documents by the exact value of a
fast field. A registered schema selects the type automatically. For example,
this request groups by a U64 field and sums `units` within each group:

```blood
let request = Aggregation { levels: [
    Level { kind: "terms", field: "batch", order: "key_asc", missing: .Some("0") },
    Level { kind: "sum", field: "units" },
] }
let rows = aggregate(index, Query {}, request)?
```

A document with batch values `[10, 2, 10]` contributes once to `2` and
once to `10`. Its units contribute once in each group. A document without
a batch joins the `0` group alongside documents with a real zero. Omit
`missing` to skip documents without a value. Child levels always read
the document's original fields.

## Types and labels

On a schemaless index, `terms` reads keywords by default. Set
`numeric_type` explicitly to read a numeric column. Use `"i64"` for raw
signed numbers. For projected documents, select the encoding used when
writing the field, or pass the schema to `typed_aggregation`.

| Field | `numeric_type` | `missing` string and output key |
| --- | --- | --- |
| I64 | `i64` | Signed decimal integer |
| U64 | `u64` | Unsigned decimal integer through `18446744073709551615` |
| Date | `i64` | Signed UTC milliseconds since the Unix epoch |
| F64 | `f64` | Finite number; both signed zeros share a key |
| Bool | `bool` | `false` or `true` |

Supply `missing` as a string in the field's original units. The collector
validates it even when no documents match. F64 literals have a 320-byte
limit. Bucket paths contain strings; float labels use JSON number formatting.

## Ordering and reduction

`key_asc` and `key_desc` compare numeric values, with `false` before `true`
in ascending order. Both `count_desc` (the default) and `count_asc` break
ties by ascending numeric key. Shard reduction combines counts and children
before applying `min_doc_count` and `size`. The bucket budget includes
groups that these options remove.

Use the same resolved type and identical `missing` string on every shard.
Keyword and signed integer terms are incompatible even if their labels
look identical. For typed keys without child levels, see
[numeric buckets](numeric-buckets.md).
