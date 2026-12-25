# Hierarchical facets

`collect_facets(index, query, request)` returns one `FacetGroup` per requested
root, in request order. Example `FacetRequest` JSON:

```json
{"field":"category","roots":["/","/books"],"size":10,"max_buckets":10000,"max_work":16777216}
```

Each group has `root`, `count` (live matches at or below the root) and
`children` (immediate children with full `path` and document `count`).
A document with `/books`, `/books/art/a` and `/books/art/b` contributes once
to `/books` and once to `/books/art`. An exact root alone adds no child.
Overlapping roots count independently. Duplicate roots and empty lists fail
with `Invalid`. Missing fields, deleted rows and values outside a root add
nothing. Empty groups remain. Query pagination has no effect.
Children sort by decreasing count, then increasing UTF-8 bytes. `size`
applies per group after counting (default 10, zero returns all).

`facet_filter(index, field, path)` returns a standalone `Query`. For
`{"field":"category","path":"/books"}`, it matches the exact tag or the
open range `(/books/, /books0)`. This excludes the empty descendant
`/books/` as well as `/books!` and `/bookstore`.
`/` selects the range `(/, 0)`. Each matching document receives one point,
including documents tagged both at the requested path and below it.
`th facet-filter INDEX` reads the example input directly. For
`th collect-facets INDEX`, wrap the `FacetRequest` in `facets` and add
an optional `query` [alongside it](cli.md#browse-a-facet-tree).

Use an indexed `Facet` on typed indexes. On untyped indexes supply a tag
field containing only valid facet paths. Collection rejects malformed values
on matching rows with `Invalid`; the filter uses raw tag comparisons and
assumes valid data. Names follow the index identifier rules. Paths start
with `/` and have no empty components. `/` alone is a request root only.
Every slash separates components. Backslashes are literal; there is no
escape syntax, decoding, case folding or normalization.

Names and requested paths allow 1,024 bytes each. Supply at most 64 roots.
`max_buckets` limits distinct children across groups before trimming
(default 10,000, maximum 100,000). `max_work` defaults to its maximum of
16,777,216 units. Each physical row costs one unit, including deleted rows,
query nonmatches and entire segments without the field. Each distinct tag
on a matching live row costs one additional unit per requested root, even
when the tag falls outside that root. For example, six rows with eight
matching row/tag pairs and three roots cost `6 + 8 × 3 = 30` units.
Comparisons consume at most 256 MiB of tag bytes, counting each root again.
All distinct child paths together may use 16 MiB before trimming. Zero
budgets fail with `Invalid`; exceeding a limit fails with `Limit` and
returns no partial results. Query evaluation has its own limits.
