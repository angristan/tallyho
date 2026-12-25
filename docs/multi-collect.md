# Collect hits, counts and buckets in one search

Call `multi_collect(index, request)` with a `MultiRequest`. The result is a
`MultiResult` with a `page` and an ordered vector of `aggregations`.
`page.total` counts all live matches. Offset and limit affect only the hits.
Set `limit: 0` for counts and buckets without ranking.

```blood
let result = multi_collect(index, MultiRequest {
    query: Query { limit: 5 },
    aggregations: [
        NamedAggregation { name: "teams", aggregation: Aggregation {
            levels: [Level { kind: "terms", field: "team", size: 10 }],
        } },
        NamedAggregation { name: "prices", aggregation: Aggregation {
            levels: [Level { kind: "stats", field: "price" }],
        } },
    ],
})?
```

`result.aggregations[0]` is a `NamedBuckets` with `name: "teams"` and
`buckets` in the same order as `aggregate`. An empty vector requests just the
page. Names must be unique ASCII identifiers (letters, digits and underscores,
no leading digit) of at most 1024 bytes. A registered schema resolves each
level as in `aggregate_shard`. For an external schema, pass the result of
`typed_aggregation` as the sibling's `aggregation`.

## Execution and limits

Plan the query and collect scoring statistics once. Call `match_rows` once per
segment. For each accepted row, increment the total, offer it to the search
heap when ranking is active, and update each sibling with `collect_groups`.
Only the final score of a ranked match must be finite. A rejected branch or
a zero boost can discard an overflowing intermediate score.

Each sibling keeps one untrimmed tree across segments. Finish each tree with
`finish_groups` after the last segment, so size cuts use global counts.
The request accepts up to 64 siblings. Its `max_buckets` defaults to 100,000
and can be lowered. Both this shared cap and each aggregation's own cap apply
before trimming. Roots are free.

Siblings share the single aggregation limits: 16,777,216 work units,
256 MiB of charged input, 16 MiB for paths, distinct keys and percentile
outputs, 100,000 distinct entries and 1,000,000 samples. Range keys in the
request have a separate combined 16 MiB cap. These counters bound collector
growth; heap and matcher memory follow ordinary search. Invalid requests
fail with `.Invalid`; exceeding a budget fails with `.Limit`. Neither returns
partial results.
