# Nested F64 histograms

Set `interval_f64` on a `histogram` level for an F64 fast field. The same
level works in a [chain](analytics.md), a [named tree](aggregation-tree.md)
or [multi_collect](multi-collect.md). For example, group ratings by category
and sum sales in each occupied bin:

```blood
let request = Aggregation { levels: [
    Level { kind: "terms", field: "category" },
    Level { kind: "histogram", field: "rating",
        interval_f64: .Some(0.5), offset_f64: .Some(0.125),
        min_doc_count: .Some(0),
        extended_bounds_f64: .Some(NumericBounds { min: 0.125, max: 4.625 }),
        hard_bounds_f64: .Some(NumericBounds { min: 0.125, max: 4.625 }) },
    Level { kind: "sum", field: "sales" },
] }
let rows = aggregate(index, query, request)?
```

The first bin covers `[0.125, 0.625)`. Both bounds select whole bins,
so the last bin includes 5.0. Missing ratings contribute nothing.
By default each document contributes once per bin under each parent.
Set `count_values: true` on the histogram to count every rating in the
bin, including duplicates. For example, two ratings of 0.5 then add two
to the first bin and the child adds the document's sales twice.
For standalone occurrence counts, see [numeric_buckets](numeric-buckets.md).

Use a finite positive width and a finite offset (default zero). Leave
`interval` at its default of 1 and omit integer bounds and offsets.
Registered schemas supply the field type. For raw columns containing
sortable F64 keys, specify `numeric_type: "f64"` explicitly.

The default minimum count is one. Zero fills gaps between occupied bins.
Only with zero can `extended_bounds_f64` widen that span or supply it
for an empty parent. `hard_bounds_f64` clips collection and filling.
Endpoints must be finite with `min <= max`. Reduction requires the same
width, offset, hard bin range and `count_values` setting across shards.
You can change the minimum count and extensions when reducing.

Paths contain the JSON number spelling of each lower edge as a string.
Ordering uses the integer bin number. Edges use binary F64 arithmetic,
`n * interval_f64 + offset_f64`, with positive zero for either zero sign.
As with standalone bins, indistinguishable edges and bin numbers reaching
2^53 in magnitude fail with `Limit`. Conflicting labels also fail.
Filling checks the clipped span before iterating. Each new bin consumes
the shared bucket, work, byte and output budgets, including its full path.
