# Missing fields

Use `missing_bucket` to count live query matches that have no value
for a field. For example, calculate price statistics for products without a brand:

```blood
let prices = Aggregation { levels: [Level { kind: "stats", field: "price" }] }
let result = missing_bucket(index, Query {}, "brand", .Some(move prices))?
```

`result.name` is `"brand"`. `result.count` includes products without a price;
only products with a price contribute to the statistics in `result.buckets`.
Pass `.None` for a count alone.

Like a [named missing bucket](aggregation-selections.md), this checks indexed
presence first, including the root of a registered JSON object. Fast-only
fields use `fast_exists`. Empty text, an empty keyword, zero, `{}` and any
value in a multivalued field count as present. A registered schema rejects
unknown and stored-only fields with `Error.Invalid`. Without a schema, a
valid field name that appears nowhere counts every live query match as missing.

The wrapper uses one [filter bucket](filter-buckets.md), ignores pagination
and skips scoring. The missing count occupies a separate root slot. The
nested aggregation can use its entire `max_buckets` allowance (default
10,000, maximum 100,000) across all levels before trimming.

The fixed work budget is 16,777,216 units. Each physical row costs two
units, one for the base query and one for the absence filter. Deleted,
superseded and nonmatching rows also count. A count alone therefore allows
up to 8,388,608 physical rows. Nested collection shares this budget, so
each unit it spends reduces the work available for scanning. Exceeding
either budget fails with `Error.Limit` and returns no partial result.
