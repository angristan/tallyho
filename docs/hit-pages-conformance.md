# Compare top_hits pages with Tantivy

Run [the optional comparison](../tests/hit_pages_conformance.py) with a
trusted Tantivy 0.26.2 Python binding. Set `TANTIVY_PATH` to the binding's
`site-packages` directory.

```sh
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/hit_pages_conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the worker imports Tantivy. It builds an in-memory index. The parent
runs `commit-typed` and `aggregate-tree` on a temporary Tallyho index.
A successful run reports 12 checks, zero failures and Tantivy segment
counts `[1, 2]`. A disagreement makes the command exit nonzero.

## What the test compares

Both engines start with four documents. The second commit replaces
`a`, deletes `c` and adds `e`. The middle page by ascending rank now
contains `e` and `d`, in that order, from different commits. The worker
requests each page directly across all live segments.

Each commit runs six root-level pages:

| Tantivy sort | from | size |
| --- | ---: | ---: |
| rank descending | 0 | 4 |
| rank ascending | 1 | 2 |
| rank descending | 3 | 2 |
| rank ascending | 1 | 0 |
| n ascending, rank descending | 0 | 4 |
| n descending, rank ascending | 1 | 2 |

The test checks the full live count, ordered IDs and every projected
field on each hit. It wraps Tantivy values in Tallyho's typed JSON
format in requested field order. With `docvalue_occurrences: true`,
`["z", "x", "z"]` and `[8, -2, 8]` must survive exactly, including order
and duplicates. Missing fields must return empty arrays.

## Where the APIs differ

These observations apply to the 0.26.2 binding and synthetic fixtures:

- `from` skips hits. In a separate four-hit probe, `offset: 1` alone
  left the page unchanged. With both `from: 2` and `offset: 1`, Tantivy
  skipped two. The comparison maps `from` to Tallyho's `hit_offset`.
- `from: 10, size: 2` on four hits triggered a Rust slice bounds panic
  in Tantivy. The routine test avoids that request. Tallyho returns
  an empty page beyond the last hit.
- Sorting repeated integers used the first value in both directions
  and put missing values first. The comparison sets `mode: "first"`
  and `missing_first: true` explicitly. Tallyho defaults to minimum
  ascending, maximum descending and missing last. Tantivy rejected
  `{"n":{"order":"asc","mode":"min"}}`.
- Sorting by the raw text field `id` or by `_score` returned null sort
  keys in the probe. A rank tie returned `c` before `b`, whereas Tallyho
  breaks ties by ascending ID. Every tested sort includes a unique rank.
  The comparison makes no claim about keyword order, scores or final ties.

See [Tallyho's page contract](tree-hit-pages.md) and
[the native tests](../tallyho/agg_hit_pages_tests.blood) for per-bucket
pages, explicit shard reduction, combined indexes and limits. This CLI
comparison checks the final page across commits; it does not inspect
Tallyho's intermediate shard state.
