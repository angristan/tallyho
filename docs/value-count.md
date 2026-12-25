# Count fast-field values

Use `{"levels":[{"kind":"value_count","field":"tag"}]}` to count every
occurrence in matching live documents. Read the integer `count` on the
row with path `["tag"]`. For `["red","red",""]` and one document without
`tag`, the answer is 3. The empty string counts; the missing field adds
zero. An empty query result still produces one row with `count: 0`.

To rank buckets by the number of values, name the metric in a
[tree](aggregation-tree.md):

```json
{"specs":[
  {"name":"topics","level":{"kind":"terms","field":"topic","size":10},
   "order_by":"tags","order_direction":"desc"},
  {"name":"tags","parent":0,"level":{"kind":"value_count","field":"tag"}}
]}
```

A repeated topic admits a document once per distinct topic. Each visit
counts all its tags. Range and histogram parents with `count_values: true`
visit children once per matching input instead. A parent's `missing` key
never supplies a value to the child. Set [the metric's own `missing`
literal](metric-missing.md) to add one value per visit without any in-domain
values. For example, `"missing":"other"` raises the keyword count above
to 4. Existing `count` stays numeric and omits the row when no values match.
`cardinality` still counts distinct keys.

## Inputs and limits

- Registered fields must be FAST. Numeric, boolean and date fields count
  every sample. Keyword, facet, IP, bytes and fast text count original
  occurrences, including equal keys. A facet contributes one full path;
  a text value contributes one complete string.
- For a [JSON fast field](json-fast.md), select one scalar domain:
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

## Tantivy 0.26.2 observations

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

See [native tests](../tallyho/value_count_tests.blood).
