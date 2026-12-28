# Named aggregation trees

Use `th aggregate-tree INDEX` to compute several results for each bucket.
Pass a JSON object with `tree` and an optional `query` on stdin. The command
includes all live matches regardless of pagination. Omit `query` to include
all live documents.

## Example

```sh
idx="$(mktemp -d)/index"
th commit "$idx" <<'JSON'
{"documents":[
  {"id":"a","tags":[{"name":"topic","value":"rust"}],"numbers":[{"name":"n","value":2}]},
  {"id":"b","tags":[{"name":"topic","value":"rust"}],"numbers":[{"name":"n","value":6}]}
]}
JSON
th aggregate-tree "$idx" <<'JSON'
{"tree":{"specs":[
  {"name":"by_topic","level":{"kind":"terms","field":"topic"}},
  {"name":"total","parent":0,"level":{"kind":"sum","field":"n"}},
  {"name":"mean","parent":0,"level":{"kind":"avg","field":"n"}},
  {"name":"best","parent":0,"level":{"kind":"top_hits","field":"n","size":1}}
]}}
JSON
```

All three children use `parent: 0`, the zero-based index of `by_topic` in
`tree.specs`. The output is a depth-first JSON array: the `rust` bucket
has `count` 2, followed by rows with `sum` 8, `avg` 4 and the hit `b`.
Each `path` pairs spec names with bucket keys or metric fields, as in
`["by_topic","rust","total","n"]`.

## Choosing a bucket

Use the [linear aggregation levels](overview.md) for `terms`, `facet`,
`range`, `histogram` and `date_histogram`. A tree also accepts `filter`,
`filters`, `missing` and `multi_terms` as roots or children. Any of these
bucket kinds can have children. Metrics and `top_hits` are leaves.
Use [`level.json`](../fields/json-fast.md#aggregate-an-exact-path) for terms,
numeric buckets and metrics on a registered fast JSON path.

By default, each matching bucket visits a document once per parent visit.
On ranges and histograms, [`count_values: true`](overview.md#counting-documents-and-values)
repeats the visit for each matching value. Children see the entire document
on every visit. Siblings can overlap, so their counts can exceed the parent
count in total.

| Kind | Default output | With `min_doc_count: 0` | Order |
| --- | --- | --- | --- |
| `terms`, `facet`, `multi_terms` | Observed keys | Same unless string `terms` enables [`zero_terms`](compatibility.md#enumeration-and-reduction) | Descending count, then ascending key |
| `range` | Occupied ranges | Every declared range | Declaration order |
| `histogram`, `date_histogram` | Occupied bins | Fill gaps per parent; [bounds](histograms.md#counts-and-bounds) can extend or clip the span | Ascending lower edge |
| `filter`, `filters`, `missing` | All declared keys, including zeros | Same | Declaration order, `other` last |

A positive `level.min_doc_count` drops smaller buckets and their subtrees
after shard reduction. Empty buckets have no hits. By default, `value_count`
emits zero and other metrics omit the row. Set [`tantivy_metrics: true`](compatibility.md#empty-results)
on a metric to emit other empty results. Children can also emit declared
selections, empty ranges or extended histogram bins.

## Select documents within a parent

Run this second request against the example index:

```sh
th aggregate-tree "$idx" <<'JSON'
{"tree":{"specs":[
  {"name":"by_topic","level":{"kind":"terms","field":"topic"}},
  {"name":"groups","parent":0,"level":{"kind":"filters"},"filters":[
    {"name":"both","query":{"allowed_ids":["a","b"]}},
    {"name":"first","query":{"allowed_ids":["a"]}}
  ],"other":"rest"},
  {"name":"second","parent":1,"level":{"kind":"filter"},"filter":{"allowed_ids":["b"]}},
  {"name":"unpriced","parent":2,"level":{"kind":"missing","field":"price"}}
]}}
JSON
```

Within `rust`, `both` counts 2, `first` counts 1 and `rest` counts 0.
The path `["by_topic","rust","groups","both","second","match","unpriced","price"]`
counts 1: document `b` has no price. Under `first` and `rest`, `second`
and `unpriced` both count 0. Set `min_doc_count: 1` on the `groups` level
to drop `rest` and its descendants.

- `filter` takes one `filter` query on the spec and emits the key `match`.
- `filters` takes a nonempty `filters` array of `NamedFilter` entries on
  the spec. Each query selects independently. Optional `other` names the
  documents in this parent that match none of these queries. Use unique
  identifiers within the list, including `other`, up to 1,024 bytes each.
- `missing` takes `level.field` and uses that field name as its key.
  An empty string, zero or any value in a repeated field counts as present.
  A registered schema requires an indexed or fast field. Indexed JSON
  checks the root; fast-only fields use [fast existence](../search/parse-operators.md#fast-field-presence).
  Unknown and stored-only fields fail validation on a typed index.

Leave `level.field` empty for `filter` and `filters`. Selection queries
ignore pagination and preserve the base query's ranking. All three kinds
accept `min_doc_count`; leave `size` and `order` unset. For standalone
counts with an optional linear child, see [filter buckets](selections.md#filter-buckets)
and [missing fields](selections.md#missing-fields).

## Tuple keys and ordering

To rank pairs by total units, pass this request to `th aggregate-tree`
on an index with `brand`, `color` and numeric `units`:

```json
{"tree":{"specs":[
  {"name":"pairs","fields":["brand","color"],"order_by":"sold","order_direction":"desc",
   "level":{"kind":"multi_terms","size":5,"min_doc_count":2}},
  {"name":"sold","parent":0,"level":{"kind":"sum","field":"units"}}
]}}
```

`multi_terms` takes 2–8 distinct fast fields on the spec. Leave
`level.field`, `numeric_type` and `missing` unset. Schemaless indexes
read tags. A document missing any part contributes nothing. Two brands
and three distinct colors produce six pairs. Each key occupies one path
element containing a JSON array of strings, as in `["pairs","[\"Acme\",\"red\"]"]`.
See [tuple keys](terms-and-tuples.md#tuple-buckets-in-named-trees) for type conversions and
[standalone multi_terms](terms-and-tuples.md#standalone-tuple-collector) for typed keys without children.

For `terms`, `facet` and `multi_terms`, choose `level.order` from
`count_desc`, `count_asc`, `key_asc` and `key_desc`. Both count orders
break ties by ascending key. Numeric terms compare numerically; tuples
compare typed parts in field order.

To [order by a direct child metric](terms-and-tuples.md#order-buckets-by-a-child-metric), omit `level.order`
and set the parent's `order_by` to the child spec name. Choose a scalar
metric such as `avg` or `value_count`. `order_direction` accepts `desc`
(default) or `asc`. Undefined metrics sort last. Ties use ascending
keys. After filtering and ordering, `level.size` keeps the first N buckets
per parent. Zero or omitted keeps all.

## Blood API and limits

`aggregate_tree(index, query, request)?` returns `Vec<Bucket>` in depth-first
order. Declare `AggregationTree.specs` in sibling order. Each `AggSpec` has
a unique ASCII identifier `name` (up to 128 bytes), one `Level`, and an
optional zero-based `parent` pointing to an earlier bucket spec. Omit
`parent` for a root. Use 1–64 specs and at most eight levels.

- `max_buckets` defaults to 10,000 (range 1–100,000). Every collected
  bucket and metric row counts before trimming. Generated empty buckets
  also count, but only under parents that survive. Internal name maps
  consume path bytes and use no bucket slots.
- All specs share the [collector limits](overview.md#limits). Tuple
  collection charges field visits, input values, combinations and encoded
  keys even when `size` is small. Range keys share a separate 16 MiB cap.
- Across the tree, each `filter`, `missing` and individual `filters`
  entry uses one of 64 query slots. `other` needs no query. Encoded
  `filter` queries, encoded `filters` arrays and the names of their
  buckets (including `other`) share a separate 16 MiB allowance.
- The base query and all selections share [query planning limits](../search/syntax.md#query-planning-limits).
  JSON scoring statistics, matching and path aggregation share
  [10,000,000 JSON work units](../fields/json-fields.md#limits).
- With any selections, each physical row costs one work unit for the
  base plus one per query slot, even for deleted rows and nonmatches.
  The engine evaluates each selection once per segment and reuses the
  result across parents. Bucket collection and filling spend the remaining
  work. [Multi-collect](multi-collect.md) shares these costs with its
  linear aggregations.

## Top hits

A `top_hits` leaf returns a `path` ending in the spec name and `"hits"`.
`count` includes every matching document in that bucket. `size` bounds the
returned `hits` array and defaults to zero, which returns `[]`. Positive
sizes share a budget of 100,000 retained hits across the tree before
parent trimming. Retained IDs use the collector's output bytes. Other
kinds omit `hits`.

Omit `field` and `order` to inherit the query's ranking. A numeric fast field
overrides the query sort: `order` defaults to `"desc"` (maximum value);
`"asc"` uses the minimum. Missing values sort last. Ties use the query
score after decay, optional tie-break field and stable ID. Each leaf scans
its explicit sort values once per document across all matching parents.

Any positive `size` enables ranking even with `query.limit: 0`. The final
score must be finite for every base match, including documents without
a group key. A [scored JSON term](../fields/json-lexical.md) in the base query
contributes BM25 just as in `search`. Selection queries only decide
membership.

For [hit projections](top-hits.md#project-fast-fields-in-a-named-tree),
set `docvalue_fields` on the spec. `docvalue_occurrences: true` preserves
repeated keyword and facet values in input order.

## Combining shards

Use [`aggregate_tree_combined`](../results/collectors.md#rank-across-snapshots) to rank candidates with
statistics from all snapshots before trimming each `top_hits` list.
This requires compatible schemas, equivalent analyzers and disjoint IDs.

Call `aggregate_tree_shard` on up to 100,000 indexes with disjoint live
documents, then `reduce_aggregation_trees(shards, request)`. Keep spec
names, order, parents, tuple fields and types, selection queries, labels
and collection settings identical. You can change bucket thresholds,
ordering, bucket sizes, histogram extensions, `max_buckets` and
[`max_values`](overview.md#limit-exact-metrics).

Reduction checks compatibility even for empty shards. With
[zero shards](selections.md#validation-without-shards),
there is no schema to compare.

- Keep each `top_hits` field, size, `order`, projection list and
  `docvalue_occurrences` setting unchanged. Even at size
  zero, an explicit selector must have the same type on every shard.
  A schemaless numeric selector differs from a typed one.
- With any positive-size `top_hits`, shards must agree on the base query
  except for `offset`, `limit` and `allowed_ids`. The types of `sort`,
  `tie_break` and `decay.field` must also agree. Each shard computes BM25
  locally. Reduction preserves those scores, so the order can differ
  from a search over a combined index.
- For every selection and, when ranked, the base query, shards compare
  the [field and analyzer dependencies](../../tallyho/aggregation/agg_identity.blood)
  of the predicates. Without ranking, callers must ensure the base
  queries select the intended population themselves.

The signature distinguishes schemaless and typed field access. It records
field kinds and indexing where relevant. Lexical predicates, including raw
text and JSON token searches, also depend on the effective analyzer.
A fieldless text search includes every indexed text field, even if a field
drops the term as a stopword. Unrelated fields can differ. The signature
normalizes tokenizer settings, stopwords and analyzed synonyms and stores
the default analyzer once.

Each shard allows 16 MiB for this signature: field names, encoded kinds,
64 bytes per recorded field and encoded normalized analyzers. A ranked
tree separately limits the encoded base query to 16 MiB before removing
pagination and the ID list from the comparison. Building the signature
uses collector work and input bytes. Reduction charges the original shard
work and input bytes plus comparisons and merging. Incompatible shards
return `.Invalid`; exhausted budgets return `.Limit`.
