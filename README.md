# Tallyho

Tallyho is an embedded full-text search library in [Blood](https://github.com/anomalyco/blood/tree/2d107f137191b2c89b36998034017627a48fbf34).
It indexes named text fields, ranks with BM25 and returns an exact match
count with each page. An open reader keeps its view of the data across
updates, deletes and compaction.

This is an experimental engine. Tantivy is the behavior reference. Tallyho
uses its own format and cannot open Tantivy indexes. Keep the source data
so you can rebuild.

[Design](docs/design.md) · [API and module contracts](docs/contracts.md) ·
[Posting format](docs/postings.md) · [Measurements](docs/performance.md)

## Try it

On x86-64-v3 Linux, the Nix build pins Blood 0.0.19 and runs the tests.
The `th` binary needs neither Python nor Rust at runtime.

```sh
th="$(nix-build --no-out-link)/bin/th"
tmp=$(mktemp -d)
idx="$tmp/index"

"$th" commit "$idx" <<'JSON'
{"documents":[
  {"id":"a","text":[{"name":"title","value":"Database migration"}],
   "tags":[{"name":"team","value":"infra"}],"numbers":[{"name":"priority","value":8}]},
  {"id":"b","text":[{"name":"title","value":"Database backups"}]}
]}
JSON

"$th" query "$idx" '+title:database -backups'
"$th" query "$idx" '"database migration"'
"$th" query "$idx" 'migart~*'
"$th" get "$idx" a
```

Each query above returns `a`. In the third query, `~*` permits one edit
against a prefix, including the transposition in `migart`. Plain words
are alternatives. `+` requires a clause, `-` excludes it, `*` matches a
prefix and `~` allows one edit against a whole word. Text analysis splits
on non-alphanumeric characters and lowercases Unicode scalars.

For filtering and pagination, pass a typed query as JSON:

```sh
"$th" search "$idx" <<'JSON'
{"clauses":[{"text":"database","boost":2}],
 "tags":[{"name":"team","value":"infra"}],
 "ranges":[{"name":"priority","low":5,"high":10}],
 "sort":"priority","offset":0,"limit":10}
JSON
echo '{"deletes":["b"]}' | "$th" commit "$idx"
"$th" compact "$idx"
"$th" stats "$idx"
```

`limit: 0` returns the count alone. Numeric sorting is descending, with
missing values last. Ties use score, then ID in ascending order. `stats.bytes`
counts encoded postings and stored documents, excluding headers and metadata.

## Embed the library

Add `tallyho/` to a Blood workspace and `Dep { name: "tallyho", caps: [.Fs] }`
to the application's package. [The CLI](cli/main.blood) shows the filesystem
and error handling. For a transient index, no filesystem service is needed:

```blood
priv fn example() -> tallyho.Page fails { tallyho.Error } {
    let index = tallyho.in_memory(tallyho.Batch { documents: [
        tallyho.Document { id: "a", text: [
            tallyho.Field { name: "title", value: "Database migration" }
        ] }
    ] })?
    tallyho.search(index, tallyho.parse("migart~*")?)?
}
```

For persistence, use `commit(root, batch)` and `open_index(root)`. Reuse the
returned `Index` for both `search` and `get`. Reopen to see a later generation.
The CLI opens a new reader per invocation, so separate commands can observe
different generations. A write with an existing ID replaces the whole document.

Use a dedicated, trusted local directory with an existing parent. Writers
create the directory with mode `0700`. They use advisory locks, atomic rename
and directory sync. Readers also need access to the writable `LOCK` file.
A commit reporting `Uncertain` requires reopening to check what was published.
A failed cleanup after compaction can leave unreferenced files. The index
contains complete documents and has no encryption or secure erasure.

## Current limits

- Each serialized document is capped at 16 MiB before compression. Each
  segment, including metadata, is capped at 256 MiB. The manifest is limited
  to 1 MiB. Compaction currently has to fit all live documents into one segment.
- Readers load segments into memory. Compaction holds the writer lock while
  rebuilding. Size limits on files do not bound total working memory.
- Prefix search seeks into a sorted dictionary. Fuzzy search scans the chosen
  fields' vocabulary. Complex Boolean queries allocate per-row state.
- The grammar covers flat clauses and contiguous phrases. FST lookup, mapped
  segments, automatic merging, language analyzers, nested queries, aggregations
  and Tantivy binary compatibility are outside this first implementation.

## Validate

With Blood 0.0.19 and Clang available:

```sh
blood test
blood check
blood lint
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/recovery.py ./th
python3 -ISB tests/oracle.py ./th
```

Add `--rust /path/to/fr` to the last command for the synthetic fast-resume
2.17.0 comparison. Both test programs create temporary indexes. The exhaustive
Python model checks scores and membership independently; the Rust comparison
covers the subset of behavior exposed by that application.
