# Filter buckets

Call `filter_buckets(index, base, request)` to count live documents that match
both `base` and each named query. Use `Query {}` as the base to include all
live documents. This API returns one list of counts with an optional linear
aggregation per entry. For filters inside other buckets, sibling metrics,
`top_hits` or shard reduction, use [selection buckets](aggregation-selections.md)
in a named tree.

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
once in each named bucket. `rest` comes last and includes only base matches
that satisfy neither filter. Zero-count entries remain in the result.

Omit `other` to skip the complement. Omit `nested` for counts alone. Otherwise
each entry runs the same [aggregation](analytics.md) with paths relative to
that entry. The index schema determines typed metrics. A missing metric value
doesn't remove the document from the outer count.

## Limits

- Supply 1–64 filters. All names, including `other`, must be unique,
  case-sensitive and match `[A-Za-z_][A-Za-z0-9_]*` (up to 1,024 bytes).
- `max_buckets` defaults to 10,000 and accepts 1–100,000. It includes all
  outer entries and every nested group before `size` trimming. The nested
  aggregation's own `max_buckets` applies separately within each entry.
  Generated [histogram bins](histogram-bounds.md) count against both limits.
  For example, one filter with no complement leaves 9,999 nested groups
  under the default outer limit. [Missing fields](missing.md) describes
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

The engine ignores pagination and disables scoring. It matches the base and
one filter at a time per segment, tracking unmatched rows for the complement.
It reads postings and columns without fetching stored documents or building
index-wide sets of matching IDs.
