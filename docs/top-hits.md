# Top hits per keyword or facet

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
segments using [search ranking](scoring.md), including numeric sort, score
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
