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
  {"name":"mean","parent":0,"level":{"kind":"avg","field":"n"}}
]}}
JSON
```

Both metrics use `parent: 0`, the zero-based index of `by_topic` in
`tree.specs`. The output is a depth-first JSON array: the `rust` bucket
has `count` 2, followed by a row with `sum` 8 and a row with `avg` 4.
Each `path` pairs spec names with bucket keys or metric fields, as in
`["by_topic","rust","total","n"]`. Missing metrics produce no row.

## Blood API and limits

`aggregate_tree(index, query, request)` returns `Vec<Bucket>` in depth-first
order. Declare `AggregationTree.specs` in sibling order. Each `AggSpec` has
a unique field-style `name`, one `Level`, and an optional zero-based `parent`
pointing to an earlier bucket spec. Omit `parent` for a root.

Match each segment once. Under each parent key, keep a separate child map
per spec. A document visits each distinct bucket once and contributes all
its values to each child. For disjoint shards, call `aggregate_tree_shard`
per index, then `reduce_aggregation_trees(shards, request)`. Merge by name
and key before filling histogram gaps, applying minimum counts, sorting or
trimming. Keep spec order, parents and collection settings identical.

A tree allows 1–64 specs, names up to 128 bytes and eight levels. All
siblings share the collector's work, byte, sample, distinct and output
budgets. `max_buckets` counts bucket and metric rows before trimming;
internal name maps have a separate cap of 100,000. Terms and fixed
histograms can have children. Other supported `Level` kinds are leaves.
Top hits are outside this API.
