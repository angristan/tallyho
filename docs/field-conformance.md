# Compare field analyzers with Tantivy

The [mixed analyzer](field-analysis.md) suite passed 58 queries per
generation across three generations (174 comparisons). It covers terms,
phrases, empty raw tokens and required clauses.

Run the optional [driver](../tests/field_conformance.py) with a release
build of `th`. Set `TANTIVY_PATH` to the trusted site-packages directory
containing the [Tantivy 0.26.2 binding](benchmark.md).

```sh
python3 -ISB tests/field_conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the isolated worker imports Tantivy. It builds an in-memory index
from synthetic documents. The parent runs `th` against a temporary typed
index. All three `Text` fields accept repeated strings.

| Field | Analysis | Query phrase `Red the Fox` |
| --- | --- | --- |
| `title` | Inherits the simple index default | `red`, `the`, `fox` at 0, 1, 2 |
| `body` | Simple with stopword `the` | `red`, `fox` at 0, 2 |
| `code` | Case-sensitive raw, including empty strings | One term `Red the Fox` |

The worker derives query tokens and offsets for these space-separated
ASCII fixtures and runs Tantivy term or phrase queries per field.
`raw_term` and `raw_phrase` bypass analysis. For an unqualified clause,
the worker skips fields that emit no tokens, takes the union of matching
IDs and sums each ID's BM25 scores in field-name order. For example,
`the` can match `code` and `title`. A document that matches `Red` in
several fields still needs `the` to satisfy a second required clause.

The driver compares totals, IDs and scores by ID after the first commit,
after replacements, an insertion and a deletion, and after compaction.
It rebuilds Tantivy from live rows for the compacted comparison. Searches
enable `tantivy_stats` and `tantivy_norms`. Score tolerances are 2e-5
relative and 1e-6 absolute.
