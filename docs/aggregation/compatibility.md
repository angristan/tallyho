# Terms and empty metrics

Use `include` and `exclude` to select string keys. To include unused keys,
set **both** `zero_terms: true` and `min_doc_count: 0`. Set
`tantivy_metrics: true` on a metric to emit a result when it has no values.

For example, send this request to `th aggregate INDEX`:

```json
{
  "query": {"allowed_ids": ["a"]},
  "aggregation": {"levels": [
    {"kind":"terms","field":"tag","include":"a.*","exclude":["archive"],
     "zero_terms":true,"min_doc_count":0,"order":"key_asc"},
    {"kind":"stats","field":"price","tantivy_metrics":true}
  ]}
}
```

If `a` has tag `apple` and price 3, and another document has tag `apricot`,
the result includes both tags. `apple` has count 1 and average 3. `apricot`
has count 0, sum 0 and a null average.

**Dictionary visibility:** this option exposes keys outside the query,
including outside `allowed_ids` and parent filters. Segment dictionaries can
retain keys from deleted or replaced documents until compaction. Only live
matches contribute counts. Enable enumeration only for callers allowed to
see the full vocabulary.

## Key selection

Both options accept a JSON string array for exact membership or a regex
string for a whole-key match. In Blood, use `include: .Some(.Values(["a",
"b"]))` or `exclude: .Some(.Regex("b.*"))`. Keys are case-sensitive. An
empty include list accepts nothing; an empty exclude list removes nothing.
Exclusion wins. Use the common subset of Blood and Tantivy regex syntax,
such as `a.*`, `[ab]+` or `red|blue`. Tallyho uses Blood's bounded regex compiler.
Omit anchors and zero-width assertions. Regex syntax and Unicode behavior
can differ.

- Apply these options to string-backed `terms` levels, including JSON `Text`
  selectors. Numeric and boolean terms reject filters and dictionary
  enumeration. Tantivy 0.26.2 returned no numeric buckets with either filter
  in local probes, even for `include: ".*"`. Numeric `min_doc_count: 0`
  alone continues to return observed keys.
- With either filter present, even `exclude: []`, only stored values
  participate. Like Tantivy 0.26.2, Tallyho skips missing rows even if the
  substitute would match the regex or list. With neither filter, the usual
  `missing` rule applies. A substitute never creates an unused key.
- Filtered keys consume no bucket slots, contribute nothing to
  [terms metadata](terms-and-tuples.md#exact-terms-metadata) and never visit children.
  Repeated occurrences still count once per document. Tallyho's metadata
  includes counts removed by a positive minimum. Tantivy omits those
  counts, so the comparison adds them from a second reference aggregation.

## Enumeration and reduction

Omitting `zero_terms` or setting it to false preserves observed-only output,
even with an explicit zero threshold. `zero_terms: true` retains the filtered
dictionary on each shard, including shards with no matches. A positive or
omitted minimum still returns only occupied keys. Set an explicit zero at
reduction to use the union of the retained dictionaries.

Keep the effective `zero_terms` setting, `include` and `exclude` identical
on every shard and in the reduction request, including array order. You can
change the minimum, order, size and metadata at reduction. The engine fills
missing keys under each surviving parent before ordering and trimming its
children. A generated key can have empty metric rows, declared ranges or
its own dictionary children. It never causes a synthetic document visit.

Each filter allows 1,024 literals, 65,536 bytes per literal and 128 KiB
total including 24 bytes per entry, or a 256-byte pattern. Trees and
multi-collection share the 16 MiB request budget for range keys and filter
data. The collector charges dictionary scans and matches to its work and
byte budgets. Each retained key costs its length plus 32 bytes from the
16 MiB output budget, with at most 100,000 distinct keys per level.
Generated buckets and metric rows consume `max_buckets` before trimming,
including under [filters](selections.md#filter-buckets) and in
[multi-collection](multi-collect.md). Exceeding a limit returns `Limit`.

## Empty results

By default, `value_count` emits zero and the other metrics omit empty rows.
With `tantivy_metrics: true`, empty results depend on the final count after
reduction. Existing [missing and singleton rules](metrics.md#supply-a-missing-value-to-a-metric) apply.

| Metric | Empty result |
| --- | --- |
| `count`, `value_count`, `cardinality`, `numeric_cardinality` | `count: 0` |
| `sum` | `sum: 0` |
| `min`, `max`, `avg` | Requested value is `null` |
| `stats`, `extended_stats` | Zero count and sum; null extrema, average, squares, variances, deviations and bounds where applicable |
| `percentiles` | One JSON `null` per requested rank, in order |

In Blood, `Bucket.empty_metric` names a metric with undefined results.
For these rows `avg` retains its numeric default; read it only when the
count is positive. `empty_percentiles` holds the absent slots, charged at
16 bytes each. Populated rows use the existing `percentiles` vector.
Ordering by an empty sum or count uses zero; undefined extrema and means
sort last in either direction.

## Reproduce the comparison

```sh
blood test tallyho/aggregation/agg_compatibility_tests.blood
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/aggregation_compatibility.py ./th --binding "$TANTIVY_PATH"
```

The [comparison](../../tests/aggregation_compatibility.py) imports the trusted
Tantivy 0.26.2 binding in a separate worker. It uses synthetic ordinary and
JSON fields. The binding returns NaN for undefined percentiles; the worker
verifies this before converting them to JSON nulls. The
[native tests](../../tallyho/aggregation/agg_compatibility_tests.blood) also check shard
reuse, nested buckets, invalid requests, budgets and JSON round trips.
