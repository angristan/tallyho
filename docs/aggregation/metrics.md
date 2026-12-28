# Value counts, statistics and missing values

Choose [`value_count`](#count-fast-field-values) for occurrences, `count`
for numeric samples or `cardinality` for distinct keys. Use
[`extended_stats`](#extended-statistics) for dispersion and bounds.
A [metric fallback](#supply-a-missing-value-to-a-metric) adds one sample
per visit without a value. To group documents by field absence instead,
use a [missing bucket](selections.md#missing-fields).

## Count fast-field values

Use `{"levels":[{"kind":"value_count","field":"tag"}]}` to count every
occurrence in matching live documents. Read the integer `count` on the
row with path `["tag"]`. For `["red","red",""]` and one document without
`tag`, the answer is 3. The empty string counts; the missing field adds
zero. An empty query result still produces one row with `count: 0`.

To rank buckets by the number of values, name the metric in a
[tree](trees.md):

```json
{"specs":[
  {"name":"topics","level":{"kind":"terms","field":"topic","size":10},
   "order_by":"tags","order_direction":"desc"},
  {"name":"tags","parent":0,"level":{"kind":"value_count","field":"tag"}}
]}
```

A repeated topic admits a document once per distinct topic. Each visit
counts all its tags. Range and histogram parents with `count_values: true`
visit children once per matching input instead.

A parent's `missing` key never supplies a value to the child. In the
example above, setting [the metric's own `missing` literal](#supply-a-missing-value-to-a-metric)
to `"other"` raises the keyword count to 4. By default, with no values,
`count` omits the row and `value_count` emits zero.

### Inputs and limits

- Registered fields need fast access. Numeric, boolean and date fields count
  every sample. Keyword, facet, IP, bytes and fast text count original
  occurrences, including equal keys. A facet contributes one full path;
  a text value contributes one complete string.
- For a [JSON fast field](../fields/json-fast.md), select one scalar domain:
  `{"kind":"value_count","json":{"field":"meta","keys":["a.b"],"kind":"Text"}}`.
  Here `a.b` is a single key. The output path ends in `meta`. Nulls,
  absent paths and other domains contribute zero by default. `Bool`, `I64`, `U64`
  and `F64` follow the same selection rules as `fast_json`.
- Without a registered schema, use the same convention as `terms`: omit
  `numeric_type` for tags or specify `i64`, `u64` or `f64` for numbers.
  Use `bool` for raw Boolean keys (0 or 1).
  Reduction checks typed field kinds and JSON selectors, even on empty
  shards. Keep typed and untyped shards separate for this metric.
- Reduction sums counts before ordering and trimming. Zero sorts as a
  number in either direction. Zero rows are generated for surviving
  parents and consume bucket and output budgets. Each numeric sample costs
  one work unit. Tag scans charge each inspected
  field name and each matching value; JSON also uses the JSON work budget.
  `multi_collect` shares limits across requests and counts before pagination.

See [native tests](../../tallyho/metrics/value_count_tests.blood).

## Extended statistics

Use `extended_stats` as a terminal level on a numeric field or numeric JSON
selector. For example, with values 1 and 3:

```json
{"levels":[{"kind":"extended_stats","field":"price","sigma":1.5}]}
```

The row has `avg: 2`, `sum_of_squares: 10` and population bounds of 0.5
and 3.5. `sigma` defaults to 2 and must be finite and nonnegative. Zero
sets all defined bounds to the average. Only `extended_stats` accepts
`sigma`. You can change it when reducing shards: Tallyho computes the
bounds after merging the counts, totals and scaled moments.

- `variance_population` and `std_deviation_population` repeat `variance`
  and `std_deviation`. The `_sampling` statistics use divisor `count - 1`.
- `std_deviation_bounds.lower` and `.upper` equal `avg ± sigma ×
  std_deviation` (minus for lower). `lower_population` and `upper_population`
  repeat those bounds. `lower_sampling` and `upper_sampling` use
  `std_deviation_sampling`.
- `sum_of_squares` accumulates scaled squares separately from the mean.
  Each product contributes its rounding error via a fused multiply-add.
  Shards merge both the running sum and its correction at a common scale.
  This improves accuracy near overflow and underflow; results still have
  finite `f64` precision.
  If the result overflows, the field is absent (`.None`). Each overflowing
  bound is `null`. Existing overflow errors for sum and variance still apply.

With no samples, `extended_stats` emits no row. With one sample, population
variance and deviation are zero, population bounds equal the sample and
sample statistics and bounds are null. The [native tests](../../tallyho/metrics/extended_stats_tests.blood)
exercise sums at the largest finite value and the smallest subnormal,
directly and after merging shards.

## Supply a missing value to a metric

Set `missing` on the metric level to supply one value when a matching
document has no values in the selected field or JSON domain.

```json
{"levels":[{"kind":"stats","field":"price","missing":"6"}]}
```

With prices `[2,4]` on one document and no price on another, this returns
count 3, sum 12, average 4, minimum 2 and maximum 6. Omitting `missing`
gives count 2 and average 3. A query with no matches adds no samples.
`value_count` still emits its zero row.

### Choose a literal

Pass a string, even for numbers. Registered fields need fast access. Validation
runs before collection, including on an empty index. The limit is 65,536
bytes per literal and 320 bytes for a float.

- `avg`, `sum`, `min`, `max`, `count`, `value_count`, `stats`,
  `extended_stats`, `percentiles` and `numeric_cardinality` accept signed
  or unsigned decimal integers, finite floats and dates in signed Unix
  milliseconds, according to the field type. Use the same literal format
  as [numeric terms](terms-and-tuples.md#numeric-terms).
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

For [JSON fast fields](../fields/json-fast.md), select a scalar domain explicitly:

```json
{"levels":[{"kind":"sum","json":{"field":"meta","keys":["a.b"],"kind":"I64"},"missing":"5"}]}
```

Here `a.b` is a single key. `[1,2,null,"x"]` contributes 3. A null, an
empty array, a string alone, an absent path or an absent `meta` field
contributes 5. All roots on the document share one selection. The result
path ends in `meta`. Use `Text` for string metrics.

### Visits, limits and reduction

Each metric reads the original document independently, including on
repeated visits under `count_values: true`. Filters restrict visits, and `multi_collect`
collects before pagination. Planning parses each numeric literal once.
Every substitution still consumes work and charges the original literal
bytes. Each metric bucket lookup charges the field name again, even for
an empty string or a repeated visit. The usual bucket, distinct-key,
percentile and JSON limits apply. Shards must agree on the exact
`missing` string. Reduction adds no further samples.

## Match Tantivy 0.26.2

Set `tantivy_metrics: true` on each metric that needs compatibility.
Omit it or use `false` for the defaults above. Shards and the reduction
request must agree on the effective setting.

```json
{"levels":[{"kind":"value_count","field":"tag","missing":"7","tantivy_metrics":true}]}
```

- With one observation, `extended_stats` retains the count, extrema,
  sum, mean and sum of squares. All variance and deviation fields and
  the entire `std_deviation_bounds` object become null. The final count
  after merging shards controls this.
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
  substitution rules.

See [empty results](compatibility.md#empty-results) for the full list of
metrics that accept `tantivy_metrics` and their output with no samples.

The [comparison](../testing/aggregation-conformance.md#compare-metrics-with-tantivy) covers JSON paths with a string
column. If an entire segment lacks the path, the pinned binding can infer
a numeric column from `"7"` and count the substitute. Tallyho always uses
the requested JSON domain, including on such segments.

See [default tests](../../tallyho/metrics/metric_missing_tests.blood) and
[compatibility tests](../../tallyho/metrics/tantivy_metric_tests.blood).

### Value count observations

An isolated Python binding probe used an in-memory index with two equal
values in one document and a second empty document. `value_count` returned
`2.0` for signed and unsigned integers, float, boolean, date, IP, facet
and raw text. A raw terms bucket had one document and child value `2.0`;
the missing bucket had child value `0.0`. An empty query on the integer
field returned `0.0`. Adding `missing: 5` raised the integer result to `3.0`.

Tallyho defines its own behavior for several inputs. The binding counted
four tokens for two copies of “Red apple” with default text analysis and
returned `0.0` for two identical byte values. Tallyho counts two inputs
in both cases. The binding returned `2.0` for a JSON path containing
`[1,1,"X",true]`; Tallyho explicitly selects the domain. The binding
returned zero for an unknown field; a registered Tallyho schema rejects it.

### Extended statistics differences

Synthetic probes of the Tantivy 0.26.2 Python binding confirmed the field
names, default multiplier and fractional and zero sigma behavior above.
The binding accepts negative sigma and reverses the bounds; Tallyho rejects
it. For two values of `1e154`, the binding returned infinity for
`sum_of_squares`; Tallyho omits that field and keeps the finite statistics.

For `extended_stats`, the binding returned a zero-count result for no
values and null variances, deviations and bounds for both zero and one
value. The [metric comparison](../testing/aggregation-conformance.md#compare-metrics-with-tantivy) checks these
differences alongside ordinary and JSON metrics.
