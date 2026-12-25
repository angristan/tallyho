# Supply a missing value to a metric

Set `missing` on the metric level to supply one value when a matching
document has no values in the selected field or JSON domain.

```json
{"levels":[{"kind":"stats","field":"price","missing":"6"}]}
```

With prices `[2,4]` on one document and no price on another, this returns
count 3, sum 12, average 4, minimum 2 and maximum 6. Omitting `missing`
gives count 2 and average 3. A query with no matches adds no samples.
`value_count` still emits its zero row.

## Choose a literal

Pass a string, even for numbers. Registered fields must be FAST. Validation
runs before collection, including on an empty index. The limit is 65,536
bytes per literal and 320 bytes for a float.

- `avg`, `sum`, `min`, `max`, `count`, `value_count`, `stats`,
  `extended_stats`, `percentiles` and `numeric_cardinality` accept signed
  or unsigned decimal integers, finite floats and dates in signed Unix
  milliseconds, according to the field type. Use the same literal format
  as [numeric terms](numeric-terms.md).
- Boolean fields support `count`, `value_count` and `numeric_cardinality`
  with `"true"` or `"false"`.
- `value_count` and `cardinality` accept complete strings for keyword
  and fast text fields, including `""`. Repeated values count separately
  for `value_count`. Both cardinality metrics merge a substitute with an
  equal real key. IP, bytes and facet fields reject substitutes because
  they require field-specific encoding or path validation.
- Without a schema, `value_count` defaults to tags. Set `numeric_type`
  to `i64`, `u64`, `f64` or `bool` to substitute in a numeric column.
  `cardinality` reads tags. Other numeric metrics default to `i64`.

For [JSON fast fields](json-fast.md), select a scalar domain explicitly:

```json
{"levels":[{"kind":"sum","json":{"field":"meta","keys":["a.b"],"kind":"I64"},"missing":"5"}]}
```

Here `a.b` is a single key. `[1,2,null,"x"]` contributes 3. A null, an
empty array, a string alone, an absent path or an absent `meta` field
contributes 5. All roots on the document share one selection. The result
path ends in `meta`. Use `Text` for string metrics.

## Visits, limits and reduction

Each metric reads the original document independently. A `terms` fallback
only chooses the parent bucket. Repeated matches under `count_values: true`
each visit the child again. Filters restrict visits, and `multi_collect`
collects before pagination. Planning parses each numeric literal once.
Every substitution still consumes work and charges the original literal
bytes. Each metric bucket lookup charges the field name again, even for
an empty string or a repeated visit. The usual bucket, distinct-key,
percentile and JSON limits apply. Shards
must agree on the exact `missing` string. Reduction combines collected
samples without adding any more.

## Match Tantivy 0.26.2

Set `tantivy_metrics: true` on each metric that needs compatibility.
Omit it or use `false` for the defaults above. Shards and the reduction
request must agree on the effective setting.

```json
{"levels":[{"kind":"value_count","field":"tag","missing":"7","tantivy_metrics":true}]}
```

- With one observation, `extended_stats` retains the count, extrema,
  sum, mean and sum of squares. All variance and deviation fields and
  the entire `std_deviation_bounds` object become null. By default,
  population variance and deviation are zero and population bounds
  equal the mean. The final count after merging shards controls this.
  If a float square overflows, Tallyho omits the sum of squares as
  usual. In that case the JSON encoder also omits the null population
  aliases and bounds; all three typed fields are still absent.
- On keyword, fast text and JSON `Text` fields, `value_count` accepts
  a finite numeric string such as `"7"` (320 bytes maximum) and rejects
  `"other"`. String `cardinality` accepts either. Both ignore the
  substitute and return zero when no strings match. For `["x","x"]`
  and one missing document, the example returns 2 and cardinality
  returns 1. The default counts are 3 and 2.
- Numeric `value_count` and `numeric_cardinality` keep their usual
  substitution rules. Other level kinds reject the option.

The [comparison](metric-conformance.md) covers JSON paths with a string
column. If an entire segment lacks the path, the pinned binding can infer
a numeric column from `"7"` and count the substitute. Tallyho always uses
the requested JSON domain, including on such segments.

See [default tests](../tallyho/metric_missing_tests.blood) and
[compatibility tests](../tallyho/tantivy_metric_tests.blood).
