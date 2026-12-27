<p align="center">
  <img src="docs/brand/tallyho.svg" width="221" height="128" alt="">
</p>

<h1 align="center">Tallyho</h1>

Tallyho is an embedded search engine written in [Blood](https://github.com/anomalyco/blood).
Use the library in your application or send JSON to the `th` command.
Both work locally, without a server or a model.

- **Search text** with BM25, phrases, prefixes, fuzzy terms and field filters.
- **Index structured data** with typed fields, JSON paths, facets and aggregations.
- **Read while writing.** A reader sees one consistent snapshot, including
  stored documents and highlights, until you reload it.
- **Add vectors if you need them.** Use exact or approximate neighbors and
  combine them with text results.

Tallyho is experimental. Keep the source data so you can rebuild.
It uses its [own index format](docs/format-v3.md) and cannot open Tantivy
indexes. See [compatibility and upgrades](docs/compatibility.md) before
sharing an index across versions.

[Try the CLI](#try-it) · [Embed in Blood](#embed-the-library) ·
[Documentation](docs/README.md) · [Benchmarks](docs/benchmarks/README.md)

## Try it

From a checkout with Nix installed, build the CLI and search two documents:

```sh
(
  set -eu
  out=$(nix-build --no-out-link)
  th="$out/bin/th"
  tmp=$(mktemp -d)
  trap 'rm -rf -- "$tmp"' EXIT
  idx="$tmp/index"

  "$th" commit "$idx" <<'JSON'
{"documents":[
  {"id":"a","text":[{"name":"title","value":"Database migration"}]},
  {"id":"b","text":[{"name":"title","value":"Database backups"}]}
]}
JSON

  "$th" query "$idx" '+title:database -backups'
  "$th" get "$idx" a
  "$th" verify "$idx"
)
```

The query returns only `a`: `+` requires a match in `title`, and `-` excludes
documents containing `backups`. The result includes a generation, an exact
`total` and a list of `hits`. Use `th search` for a JSON query or
`th --help` to list the commands. The [CLI guide](docs/cli.md) covers
updates, filters, sorting, pagination and highlights.

The [build](default.nix) pins [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25)
through [blood-nix v0.6.0](nix/blood.nix). On Linux it produces a static
musl executable. The x86-64 compiler requires x86-64-v3; the resulting CLI
targets a generic CPU. To cross-compile on Linux, pass
`--argstr target aarch64-linux`. See [build targets](docs/compatibility.md#build-targets)
for CPU requirements and experimental macOS support.

## Embed the library

Add `tallyho` and Blood’s `pkg/regex` to your workspace. Include
`pkg/verify` when running tests. Declare
`Dep { name: "tallyho", caps: [.Fs, .Scheduler] }` in your package.
See the [workspace](workspace.blood) and [CLI manifest](cli/package.blood).

```blood
priv fn example() -> tallyho.Page fails { tallyho.Error } {
    let index = tallyho.in_memory(tallyho.Batch { documents: [
        tallyho.Document { id: "a", text: [
            tallyho.Field { name: "title", value: "Database migration" }
        ] }
    ] })?
    defer tallyho.close(move index)
    tallyho.search(index, tallyho.parse("migart~*")?)?
}
```

The fuzzy prefix `migart~*` matches “migration” despite the transposed
letters. To persist documents, use `commit(root, batch)?` and
`open_index(root)?`. A write to an existing ID replaces the entire document.
Reuse the reader for queries and call `reload_if_changed(root, mut index)?`
between requests. See the [API guide](docs/contracts.md) for a persistent
example and error handling.

## Choose a feature

| Task | Start here |
| --- | --- |
| Define fields and analyze text | [Schema](docs/schema.md) · [Analysis](docs/analysis.md) · [JSON](docs/json-fields.md) |
| Rank and display results | [Queries](docs/query.md) · [Scoring](docs/scoring.md) · [Highlights](docs/highlighted.md) |
| Explore a result set | [Facets](docs/facet-collector.md) · [Aggregations](docs/aggregation-tree.md) |
| Search conversations | [Passages](docs/passages.md) · [Citations](docs/conversations.md) |
| Combine lexical and vector search | [Hybrid queries](docs/hybrid.md) · [HNSW](docs/ann.md) |
| Update an index | [Writers](docs/writer.md) · [Live readers](docs/live-readers.md) · [Maintenance](docs/maintenance.md) |

## Operate a local index

Use a trusted directory. Stored files may contain text even when a field is
hidden from results. Tallyho provides neither encryption nor secure erasure.
Keep backups outside the index directory. If a commit returns `Uncertain`,
reopen the index and check its generation and application checkpoint before
retrying. See [transaction guarantees](docs/transactions.md) and
[recovery](docs/garbage-collection.md).

## Run the integration checks

The default build runs the native engine tests, checks and lint. The
optional checks also build and test the benchmark and run the Python
standard-library CLI tests against `th`:

```sh
nix-build checks.nix --no-out-link
```

For the source layout, independent comparisons and benchmark drivers, see
[development and testing](docs/README.md#development-and-testing).

## License

[MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for the
included algorithms and data.
