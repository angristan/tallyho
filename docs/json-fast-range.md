# Range queries on fast JSON fields

Use a fast range to filter a `.Json` field with `fast: .Some(true)`, even
when `indexed: false` and `stored: .Some(false)`. Both helpers return a
`Clause` for the usual query, aggregation filter and delete APIs.

```blood
let affordable = tallyho.typed_json_fast_number_range(schema, "meta", ["price"],
    .Some(.U64(10)), .Some(.F64(12.5)), true, false)?
let enabled = tallyho.typed_json_fast_range(schema, "meta", ["enabled"],
    .Some(.Bool(true)), .None, true, true)?
```

The first clause matches `10`, `10.0` and `12.25`. It skips `12.5`,
`"10"`, nulls and missing values. An array such as `[8, 15]` misses:
one value at the exact path must satisfy both bounds. Multiple matches
score once. Supply at least one path component; `["a.b"]` selects a
literal key and `["a", "b"]` selects a nested key.

- `typed_json_fast_range` (`JsonPredicate.FastRange`) requires endpoints
  in one domain: `.I64`, `.U64`, finite `.F64`, `.Bool` (`false < true`) or
  `.Date` (Unix milliseconds with [date inference](json-compatibility.md)).
  Integers that fit both integer domains appear in both. A floating-point
  value such as `10.0` only appears in the floating-point domain.
- `typed_json_fast_number_range` (`JsonPredicate.FastNumberRange`) accepts
  mixed numeric endpoints and compares [numbers](json-number.md) across
  domains without rounding integers to binary64. It skips Booleans and dates.

The last two arguments include or exclude the lower and upper endpoints,
respectively. Use `.None` for an open side. Missing both endpoints or
reversing them is invalid. Planning also checks direct predicates on an
empty index. The queries scan existing scalar projections under the JSON
work budget. They require no rebuild. `typed_json_range`,
`typed_json_number_range` and the existing range parser still require
indexed access.

## Tantivy Python 0.26.2 comparison

With `add_json_field("meta", fast=True)`, `Index.parse_query` accepted
`meta.x:{1 TO 3}`. It matched `2`, `2.0` and `2.5`, skipping `[1, 3]`,
`"2"`, null and Booleans. With `fast=False`, search rejected the JSON
range. The binding rejected `indexed=False` on `add_json_field`, so this
probe could not isolate an unindexed field.

`Query.range_query` rejected `meta.x` as an unknown field for integer and
float types and rejected JSON and Boolean field types. Searching the
parsed `meta.x:[true TO true]` also failed. The probe establishes only
the numeric parser behavior above.
