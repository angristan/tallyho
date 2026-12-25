# Paging hits within each bucket

Use `hit_offset` and `hit_sort` on a named `top_hits` spec. This tree skips
the first two documents in each team and returns up to three more:

```json
{
  "specs": [
    {"name":"teams", "level":{"kind":"terms","field":"team"}},
    {"name":"best", "parent":0, "level":{"kind":"top_hits","size":3},
     "hit_offset":2,
     "hit_sort":[
       {"field":"price","ascending":true,"mode":"min"},
       {"field":"brand","kind":"keyword","ascending":true},
       {"field":"","kind":"score"}
     ],
     "docvalue_fields":["price","brand"]}
  ]
}
```

Each leaf counts every matching document in its parent. The returned
`hit_fields` rows follow the page's hits in order. A zero size counts
without retaining hits, even with a positive offset. An offset beyond
the last match returns an empty page. The outer query's pagination
controls only the regular search page in `multi_collect`.

In Blood, use `hit_offset: .Some(2)`. Omitting the offset means zero.
Omitting `hit_sort` or passing an empty list keeps the existing query or
`level.field` order. With explicit keys, leave `level.field` and
`level.order` empty. The query can still rank its own page separately.

## Ordering

Supply up to eight keys in priority order. Each uses the
`search_sorted` conventions: descending by default, `ascending: true`
for ascending, missing values last unless `missing_first: true`.
Remaining ties use ascending document ID. Score participates only
when explicitly listed in a nonempty key list.

- `number` (default): select the maximum for descending or minimum for
  ascending. Set `mode` to `first`, `min` or `max` to override selection.
- `keyword`: select the lexicographically greatest or least value in
  the same way. `mode: "first"` selects the first string in source order.
  An empty string is a present value.
- `score` and `id`: use an empty field name. These keys always have a
  value, so leave `missing_first` false.

Only `number`, `keyword` and `json` accept a mode. Typed indexes require matching
fast fields, including for empty snapshots and zero-size pages.

### JSON keys

Use an empty outer `field` and put the fast JSON field, path and scalar
type in `json`. This key sorts by the first signed integer under the
literal key `list.price` inside `offer`, lowest first:

```json
{"field":"","kind":"json","ascending":true,"mode":"first",
 "json":{"field":"meta","keys":["offer","list.price"],"kind":"I64"}}
```

Supply at least one path component. Choose `Text`, `I64`, `U64`, `F64`
or `Bool`. Selection follows the same defaults and modes as `number`,
including for raw strings. `first` takes the first value of that type in
source order across arrays, duplicate members and repeated roots. A path
with no value of the requested type counts as missing. Nulls and empty
arrays contribute no values; an empty string is a present `Text` value.

## Reduction and limits

The offset plus size must fit within 100,000. For positive sizes each
shard keeps that many candidates per bucket, or all matches if fewer.
The reducer merges these prefixes and skips the offset once. Keep the
same page settings, key order, options and field types across shards.
Use `aggregate_tree_combined` for scores based on global statistics.
Reducing independent shards preserves their local scores.

The tree shares 100,000 retained hit slots across leaves and parents.
The 16 MiB output budget includes retained IDs, 64 bytes per explicit
key, selected keyword and JSON string bytes, and projected fields, including candidates
skipped at emission. Repeated values, keyword scans, key copies and
shard merges also consume aggregation work or byte budgets. A deep
page can reach a limit even if the final response is small.

Shards own the selected values, so you can close their indexes before
reduction. Keep the same JSON field, path and scalar type across shards.
Each parent visit charges JSON lookups and value scans to the shared
query budget. Combined collection shares that budget across snapshots;
`multi_collect` shares it across collectors.

## Reference coverage

The [page comparison](hit-pages-conformance.md) maps Tantivy 0.26.2's
`from` to `hit_offset` and checks one- and two-key numeric sorts across
two commits. It compares ordered IDs and duplicate projections. The
[bucket comparison](aggregation-options-conformance.md) adds overlapping
terms buckets, missing values and sibling metrics.

The fixtures give each document a unique final numeric key. They do
not cover ties, keyword or JSON sorting, scores or resource limits.
See the native [page tests](../tallyho/agg_hit_pages_tests.blood) and
[JSON tests](../tallyho/agg_hit_json_tests.blood) for those contracts.
