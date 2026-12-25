# Compare registered JSON fields with Tantivy

Run the optional [driver](../tests/json_conformance.py) with a release
build of `th` and Python 3.14. Set `TANTIVY_PATH` to the trusted
site-packages directory from the [official signed Nix package for
Tantivy 0.26.2](benchmark.md).

```sh
python3 -ISB tests/json_conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the isolated worker imports Tantivy. It builds an in-memory index.
The parent writes the same synthetic rows to a temporary format 10 index
with `commit-typed`. It compares totals and sorted document IDs after the
initial commit, after a replacement, insertion and deletion, and after
`compact`. The worker rebuilds the last snapshot from live rows. Scores
and result order are outside the comparison.

## Shared queries

Each case pairs Tantivy syntax with a `th query-typed` expression.
For example, `meta.items.name:red` searches `meta:["items","name"]@text:"red"`,
while `meta.items\.name:red` searches the single key `meta:["items.name"]@text:"red"`.
The phrase `"red fox"` occurs in one string on one row and across two
array elements on another. An integer range over `[1, 9]` checks that
one element must satisfy both bounds of `[2 TO 7]`. The 18 shared queries
per generation include four [mixed numeric ranges](json-number.md):
`meta:["x"]@number:[1 TO 10]` and `meta:["x"]@number:{1 TO 2}` both
match `1.5`. The other two cover a negative number and an array of objects.

The suite also checks Boolean values, signed integers, floats, Boolean
groups and filters on ordinary `title` and `team` fields. The `raw` JSON
field uses a case-sensitive raw tokenizer for whole strings. `2024-02-29`
is a literal string; the suite makes no claims about date parsing.

## Differences checked separately

- **Numeric ranges.** Tantivy's `meta.x:[1 TO 10]` matches `1.5`.
  In `th`, `meta:["x"]@i64:[1 TO 10]` excludes it and
  `meta:["x"]@f64:[1 TO 10]` includes it.
- **Path existence.** Tantivy 0.26.2 rejects `meta.x:*` with
  `Unsupported query: Range query need to target a specific field.`
  In `th`, `meta:["x"]@exists` matches `1.5`, `null` and `[]` and
  skips rows without `x`.
