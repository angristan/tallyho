# Check paginated hits and sibling metrics together

Run [the optional test](../tests/aggregation_options_conformance.py) with
a release build and the trusted Tantivy 0.26.2 Python binding. Set
`TANTIVY_PATH` to its `site-packages` directory.

```sh
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/aggregation_options_conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the worker imports Tantivy. It builds an in-memory index. The parent
uses a temporary Tallyho index, prints JSON and exits nonzero on disagreement.

Each generation runs one tree. The `red` and `blue` terms buckets share
documents `a` and `e`. Each bucket skips its first hit and returns two,
sorted by `group` ascending then `rank` descending. Sibling `extended_stats`
and `value_count` include every number in the bucket, substituting −10 once
per document without numbers. Generation two deletes `b`, moves `d` from
blue to red with new values and adds `f` to blue.

| Generation | Team | Documents | Page IDs | Value count | Sum |
| --- | --- | ---: | --- | ---: | ---: |
| 1 | red | 3 | e, a | 4 | −14 |
| 1 | blue | 4 | a, d | 6 | 1 |
| 2 | red | 3 | a, d | 4 | −14 |
| 2 | blue | 4 | a, f | 6 | 6 |

The test matches rows by path and checks ordered IDs and typed projections
exactly. With `docvalue_occurrences=true`, `a` retains tags `[a, x, a]`
and numbers `[3, 3]` in both buckets. Document `d` changes from `[0, 7]`
to `[]`. Counts, sums and extrema must match exactly. Other statistics,
including deviation bounds, use relative and absolute tolerances of `1e-12`.

The sort pairs are unique. Identical match-all scores therefore play no
role in the page comparison. Separate probes found that Tantivy required
`sort`, accepted `offset: 1` but returned the first page, and rejected
`count` as an unknown aggregation. The tree maps Tallyho's `hit_offset`
to `from` and compares `value_count` directly.
