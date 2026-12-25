# Search across JSON number types

Use `@number` on an [indexed JSON field](typed-json-design.md) when
producers write the same quantity in different ways. For example,
`meta:["price"]@number:12` matches `12`, `12.0` and `1.2e1`. It skips
`"12"`, booleans and nulls. Use `@i64`, `@u64` or `@f64` to restrict the
search to an explicit domain.

| Query | Match |
| --- | --- |
| `meta:["price"]@number:[10 TO 12.5}` | At least 10 and below 12.5 |
| `meta:["price"]@number:>=10` | At least 10 |
| `meta:["price"]@number:[* TO 10]` | At most 10 |

Brackets include endpoints and braces exclude them. One value must
satisfy both bounds, so `[8, 15]` misses the first range. A document
scores once per clause even when several values match.

```blood
let equal = tallyho.typed_json_number(schema, "meta", ["price"], .U64(12))?
let range = tallyho.typed_json_number_range(schema, "meta", ["price"],
    .Some(.I64(10)), .Some(.F64(12.5)), true, false)?
```

Supply at least one endpoint. Use `.None` for an open end. Each endpoint
can be `.I64`, `.U64` or a finite `.F64`. Both helpers produce a
`JsonPredicate.NumberRange` clause. `typed_json_equal` and
`typed_json_range` keep their single-domain behavior.

Query literals follow JSON number syntax with a 256-byte limit per
number. Integers must fit in the range −2⁶³ through 2⁶⁴−1. A decimal
point or exponent selects binary64, with the same rounding as ingestion.
Comparisons use the resulting values exactly: `9007199254740993` is
greater than `9007199254740992.0`, while `9007199254740993.0` rounds to
`9007199254740992.0`. Signed zeros compare equal.

The query reads the existing integer and floating-point projections.
Existing indexes need no rebuild.
