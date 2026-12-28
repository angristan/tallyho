# Filter and missing buckets

Use a [named tree](#select-documents-in-a-named-aggregation-tree) for
selections inside other buckets, sibling metrics, `top_hits` or shard
reduction. For a list of counts with an optional linear aggregation per
entry, call [`filter_buckets`](#filter-buckets). For a single field
absence check, call [`missing_bucket`](#missing-fields).

All three APIs count live base-query matches regardless of pagination.
A document can match several named queries. The optional `other` bucket
comes last and counts only documents that match none of them. Within
each list, use unique, case-sensitive names matching `[A-Za-z_][A-Za-z0-9_]*`
(up to 1,024 bytes), including `other`.

## Select documents in a named aggregation tree

Use `filter`, `filters` or `missing` at the root of a [tree](trees.md)
or under any bucket. Each selection sees only live base-query matches in
its parent. Its children see the whole document once per matching bucket.

Pass this request to `th aggregate-tree INDEX` to split two overlapping
lists of IDs and count documents without a price in each group:

```json
{
  "tree": {
    "specs": [
      {"name":"groups", "level":{"kind":"filters"}, "filters":[
        {"name":"first", "query":{"allowed_ids":["a","b"]}},
        {"name":"second", "query":{"allowed_ids":["b","c"]}}
      ], "other":"rest"},
      {"name":"unpriced", "parent":0, "level":{"kind":"missing","field":"price"}},
      {"name":"chosen", "level":{"kind":"filter"}, "filter":{"allowed_ids":["b"]}}
    ]
  }
}
```

With live IDs `a`, `b`, `c` and `d`, only `b` lacking a price:

- `filters` emits `first`, `second` and `rest` in that order, with counts
  2, 2 and 1. `b` contributes to both lists. The optional `other` bucket
  gets only `d`, which matches neither query.
- `missing` uses the field name as its key. The path
  `["groups","first","unpriced","price"]` has count 1. The corresponding
  counts under `second` and `rest` are 1 and 0.
- `filter` takes one query and uses the key `match`. The independent root
  `["chosen","match"]` counts `b` once.

Put `filter`, `filters` and `other` on the spec. Put `field` on the `missing`
level.

### Field presence

Both `missing` and `missing_bucket` check indexed presence first (`exists`,
or root existence for indexed JSON). Fast-only fields use
[fast_exists](../search/parse-operators.md#fast-field-presence). Zero, empty text, an empty keyword, an
indexed empty JSON object and any value in a multivalued field count as
present. A registered schema rejects unknown and stored-only fields with
`Error.Invalid`. Without a schema, a valid field name that appears nowhere
counts every live query match as missing.

### Empty buckets and ordering

Omit `level.min_doc_count` or set it to `0` to emit every declared key,
including `other`, even with no matches or zero shards. Tallyho fills
empty keys only under parents that survive trimming. An empty selection
can have empty selection children. By default, with no samples, `avg`
omits the row and `value_count` emits zero. See [empty results](compatibility.md#empty-results).

Set `min_doc_count` to `1` to omit empty branches. Any positive minimum
applies to each merged count. A document matching a discarded filter
still stays out of `other`.

Selections have fixed order and reject `size` above zero, `order` and
`order_by`. To rank groups within a selection, add a grouping child such
as [tuple buckets](terms-and-tuples.md#tuple-buckets-in-named-trees) and see [ordering by a direct
scalar metric](terms-and-tuples.md#order-buckets-by-a-child-metric).

### Validation without shards

`reduce_aggregation_trees([], tree)` checks every `filter` and every
entry in `filters`, even if `min_doc_count` removes all buckets. It
checks query controls, Boolean nodes, clause options, operands and size
limits. For example, a malformed regex or repeated phrase position
returns `.Invalid`; a JSON path longer than 32 keys returns `.Limit`.

With no shard, Tallyho cannot check field access or run the field
analyzer. A term containing two words can pass this check because a raw
tokenizer can keep it as one token. An empty index still has an analyzer
and may have a schema, so it runs full query planning.

### Execution and limits

The tree allows 64 selection queries total. Each `filter`, `missing` and
entry in a nonempty `filters` list uses one slot. `other` uses none.
Encoded filter declarations and filter-list keys share a 16 MiB limit.
On each index, the base query and all selections, including generated
`missing` queries, share the [planning budgets](../search/syntax.md#query-planning-limits).

With selections, each segment costs one work unit per physical row for
the base query plus one per selection query, including deleted rows.
Tallyho reuses membership across parents. Collection, overlapping branches
and empty-key generation also spend the 16,777,216 work units. Collected
buckets before trimming and generated keys count toward `max_buckets`.
[Multi-collect](multi-collect.md) shares these budgets across collectors.

Each `filter` or `filters` query can use [global filters](../search/syntax.md#global-filters)
such as `tag_filters` and excluded ranges to narrow its bucket.
`top_hits` children use the base
query's scores. Even a [scored JSON term](../fields/json-lexical.md) inside a
selection only filters documents. All leaves share
the tree's limit of 100,000 retained hits.

Use disjoint live documents, compatible schemas and the same base search
on all shards. Keep selection queries, names, order and `other` identical.
You can change `min_doc_count` at reduction. [Shard checks](trees.md#combining-shards)
distinguish indexed and fast-only `missing` checks. An explicit
`fast_exists` alone ignores indexing. JSON presence and scalar comparisons
allow different analyzers; JSON token predicates require equivalent
analysis. See the [conformance checks](../testing/aggregation-conformance.md)
for how the tests compare these counts with Tantivy.

## Filter buckets

Call `filter_buckets(index, base, request)` with 1–64 named queries.
Use `Query {}` as the base to include all live documents.

```blood
let request = FilterBuckets {
    filters: [
        NamedFilter { name: "red", query: Query { clauses: [Clause { text: "red" }] } },
        NamedFilter { name: "cheap", query: Query {
            ranges: [Range { name: "price", low: 0, high: 10 }]
        } },
    ],
    other: .Some("rest"),
    nested: .Some(Aggregation { levels: [Level { kind: "stats", field: "price" }] }),
}
let results = filter_buckets(index, Query {}, request)?
```

The result is a `Vec<FilterBucket>` in request order. Each entry has a `name`,
an exact document `count` and a `buckets` vector. A cheap red document counts
once in each named bucket and stays out of `rest`. Zero-count entries
remain in the result.

Omit `other` to skip the complement. Omit `nested` for counts alone. Otherwise
each entry runs the same [aggregation](overview.md) with paths relative to
that entry. The index schema determines typed metrics. A missing metric value
doesn't remove the document from the outer count.

### Limits

- `max_buckets` defaults to 10,000 and accepts 1–100,000. It includes all
  outer entries and every nested group before `size` trimming. The nested
  aggregation's own `max_buckets` applies separately within each entry.
  Generated [histogram bins](histograms.md#counts-and-bounds) count against both limits.
  For example, one filter with no complement leaves 9,999 nested groups
  under the default outer limit. [Missing fields](#missing-fields) describes
  the separate root allowance for `missing_bucket`.
- `max_work` defaults to its maximum, 16,777,216. Each physical row costs
  one unit for the base and one per filter, including deleted rows. Nested
  collection spends the remaining units using the ordinary collector charges.
  This budget measures row scans and collection, not query planning or
  individual postings operations. Collector byte, sample and distinct-value
  limits apply across the request.

Invalid requests, including zero budgets, fail with `Error.Invalid`. Exceeding
a limit fails with `Error.Limit` and returns no partial counts. Query planning
and nested validation run even on an empty index.

The engine disables scoring. It matches the base and
one filter at a time per segment, tracking unmatched rows for the complement.
It reads postings and columns without fetching stored documents or building
index-wide sets of matching IDs.

## Missing fields

Use `missing_bucket` to count live query matches that have no value
for a field. For example, calculate price statistics for products without a brand:

```blood
let prices = Aggregation { levels: [Level { kind: "stats", field: "price" }] }
let result = missing_bucket(index, Query {}, "brand", .Some(move prices))?
```

`result.name` is `"brand"`. `result.count` includes products without a price;
only products with a price contribute to the statistics in `result.buckets`.
Pass `.None` for a count alone.

The wrapper uses one filter bucket with the same [field presence](#field-presence)
rules as a named tree. It skips scoring and gives the missing count a
separate root slot. The nested aggregation can use its entire `max_buckets`
allowance (default 10,000, maximum 100,000) across all levels before trimming.

The fixed work budget is 16,777,216 units. Each physical row costs two
units, one for the base query and one for the absence filter. Deleted,
superseded and nonmatching rows also count. A count alone therefore allows
up to 8,388,608 physical rows. Nested collection shares this budget, so
each unit it spends reduces the work available for scanning. Exceeding
either budget fails with `Error.Limit` and returns no partial result.
