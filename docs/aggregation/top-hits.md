# Top hits and pagination within buckets

Use `top_hits` to return the three best matches for each of the ten most
frequent topics. Use `facet_top_hits` to group by immediate children of a path.

```blood
let topics = tallyho.top_hits(index, query, "topic", 10, 3)?
let books = tallyho.facet_top_hits(index, query, "category", "/books", 10, 3)?
```

Both functions return `Vec<TopHits>` and can fail with `Error`. Each group
has a string `key`, a `u64` document `count` and a `Vec<Hit>` named `hits`.
For example, with one hit requested per group:

```json
[{"key":"red","count":3,"hits":[{"id":"c","score":1.5}]}]
```

The collector scans live matches in the captured index, ignoring `query.offset`
and `query.limit`. A document contributes once to each distinct value. Missing
values contribute nothing. For facets, `/books/art` and `/books/art/design`
both contribute to `/books/art` under `/books`. Paths outside the prefix,
the prefix itself and malformed paths are skipped. Use `/` or `""` for the
root.

Groups sort by descending count, then ascending key. `size` limits groups;
zero returns all. Each group retains its best `per_group` hits across all
segments using [search ranking](../search/scoring.md), including numeric sort, score
decay, tie-break field and stable ID. A zero `per_group` skips scoring and
returns empty hit lists. Counts always include all matching documents in the
group. Collection reads index metadata, postings and columns without loading
stored documents.

## Limits

The collector returns `Error.Limit` if any budget is exceeded, even when
`size` would later omit a group. Heaps grow as hits arrive.

| Resource | Maximum |
| --- | ---: |
| Field name and facet prefix, each | 1,024 bytes |
| Distinct groups | 100,000 |
| Hits retained across all groups | 100,000 |
| Distinct keys plus retained IDs, before JSON escaping | 16 MiB |
| Tag values examined plus IDs considered for ranking | 256 MiB |
| Collection steps | 16,777,216 |

One step covers a matching row in a segment with the field, one covers each
tag value examined, and one covers each document-group pair ranked. Repeated
IDs count once per group. These budgets apply to grouping in addition to
ordinary query planning, scoring and per-segment matching costs. Invalid
field names and malformed facet prefixes return `Error.Invalid`.

## Project fast fields in a named tree

To return values alongside the ranked hits, set `docvalue_fields` on a
[`top_hits` spec](trees.md#top-hits). For example, return the
two highest prices per topic, together with each hit's title and price:

```json
{"specs":[
  {"name":"topics","level":{"kind":"terms","field":"topic"}},
  {"name":"best","parent":0,"level":{"kind":"top_hits","field":"price","size":2},
   "docvalue_fields":["title","price"]}
]}
```

For each emitted `best` bucket, `hit_fields[i]` belongs to `hits[i]`.
Each row contains one `HitField { name, values }` per requested field in
request order. Here `hit_fields[i][0].values` holds the title values and
`hit_fields[i][1].values` holds the prices. The values have the same
`TypedValue` variants, order and repetitions as `fast_values(index, id,
.Typed(name))`. A missing field has `values: []`. With `size: 0`, both
arrays are empty. Omitting `docvalue_fields` or passing `[]` leaves
`hit_fields` out of the result.

To keep repeated keyword and facet values in input order, add
`"docvalue_occurrences":true` beside `docvalue_fields`. This selects
[`.TypedOccurrences`](../fields/fast-fields.md) for all projected fields.
The default keeps the first occurrence of each keyword and facet.
Specify the flag only with a nonempty projection list. The effective
setting must agree across shards.

Request up to 64 distinct fast fields per leaf, each with a name of at
most 1,024 bytes. A typed schema is required; enable `fast` explicitly
for text. JSON fields require a path and a value domain, so a field name
alone cannot select them. Validation runs even when no documents match.
Shard reduction checks names, order and types even on empty shards.

Each shard reads values only for hits retained after ranking, before
parent trimming. Every occurrence in a bucket uses the tree's work,
input and 16 MiB output budgets. Each field and value costs one step
and 64 bytes, plus field names and encoded tag keys. Looking up the hit
and scanning tags to preserve repeated occurrences also consume
work and input bytes. Reduction charges the cost of copying projected
fields before merging each shard heap and frees the output allowance
for displaced hits. These limits also apply to trees in `multi_collect`.

## Paging hits within each bucket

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

### Ordering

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

#### JSON keys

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

### Reduction and limits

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

### Reference coverage

The [page comparison](../testing/aggregation-conformance.md#compare-top_hits-pages-with-tantivy) maps Tantivy 0.26.2's
`from` to `hit_offset` and checks one- and two-key numeric sorts across
two commits. It compares ordered IDs and duplicate projections. The
[bucket comparison](../testing/aggregation-conformance.md#check-paginated-hits-and-sibling-metrics-together) adds overlapping
terms buckets, missing values and sibling metrics.

The fixtures give each document a unique final numeric key. They do
not cover ties, keyword or JSON sorting, scores or resource limits.
See the native [page tests](../../tallyho/aggregation/agg_hit_pages_tests.blood) and
[JSON tests](../../tallyho/aggregation/agg_hit_json_tests.blood) for those contracts.
