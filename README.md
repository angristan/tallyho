<p align="center">
  <img src="docs/brand/tallyho.svg" width="221" height="128" alt="">
</p>

<h1 align="center">Tallyho</h1>

Tallyho is an embedded search engine written in [Blood](https://github.com/anomalyco/blood).
Your application can search in memory or keep an index in a local directory.
You can also query and update an on-disk index by piping JSON to the
`th` command.

Full-text search and structured filters work without a server or a model.
If you have embeddings, you can combine keyword and vector results.

[Run the example](#try-it) · [Blood API](#embed-the-library) ·
[CLI](#use-the-cli) · [Documentation](docs/README.md) · [Benchmarks](docs/benchmarks/README.md)

## Try it

The [example app](examples/quickstart/app/main.blood) indexes two notes and
searches for `title:migartion~`. It finds **Database migration**: the `~`
allows one edit, including swapping the `r` and `a`. Then the app renames
the note to **Database cutover** before opening the search result.

Run it with [Nix](https://nixos.org/download/) on
[Linux x86-64-v3 or ARM64](docs/compatibility.md#build-targets):

```sh
git clone --depth 1 https://github.com/angristan/tallyho.git
cd tallyho
out=$(nix-build examples/quickstart --no-out-link) && "$out/bin/quickstart"
```

```text
Matches: 1 (first ID: plan)
Before reload: Database migration
After reload: Database cutover
Matches after reload: 0
```

**The reader keeps the version that matched.** Opening `plan` still shows
the original title. Once the reader reloads, the same ID returns the new
title and the old query has no matches. The app removes its temporary
index on exit.

## Embed the library

Copy [`tallyho/`](tallyho/) into your [workspace](examples/quickstart/workspace.blood).
The [example build](examples/quickstart/default.nix) also copies `pkg/regex`
and its test dependency `pkg/verify` from the Blood release that matches
the compiler. In your app’s [package manifest](examples/quickstart/app/package.blood),
add this to `deps`:

```blood
Dep { name: "tallyho", caps: [.Fs, .Scheduler] }
```

For a small collection, build the index in memory:

```blood
priv fn search_notes() -> tallyho.Page fails { tallyho.Error } {
    let index = tallyho.in_memory(tallyho.Batch { documents: [
        tallyho.Document { id: "plan", text: [
            tallyho.Field { name: "title", value: "Database migration" }
        ] }
    ] })?
    defer tallyho.close(move index)
    tallyho.search(index, tallyho.parse("title:migartion~")?)?
}
```

On disk, `commit(root, batch)?` publishes the whole batch atomically.
Reusing an ID replaces the entire document. Open a reader with
`open_index(root)?` and reuse it for search, highlights and retrieval.
Call `reload_if_changed(root, mut reader)?` between requests to pick up edits.
See the [API guide](docs/contracts.md) for writes, snapshots and errors.

## Use the CLI

From the repository root, build `th` and run the same search:

```sh
(
  set -eu
  th="$(nix-build --no-out-link)/bin/th"
  tmp=$(mktemp -d)
  trap 'rm -rf -- "$tmp"' EXIT

  "$th" commit "$tmp/notes" <<'JSON'
{"documents":[
  {"id":"plan","text":[{"name":"title","value":"Database migration"}]},
  {"id":"backup","text":[{"name":"title","value":"Database backups"}]}
]}
JSON
  "$th" query "$tmp/notes" 'title:migartion~'
)
```

The first line confirms the commit. The second gives the snapshot
generation, exact match count and ranked hits:

```jsonl
{"generation":1}
{"generation":1,"total":1,"hits":[{"id":"plan","score":1.0}]}
```

Change the query to `'+title:database -backups'` to require `database` in
the title and exclude `backups`. For JSON queries, use `th search` with
a request on stdin.

Each CLI read opens a fresh snapshot. A commit between `th query` and
`th get` can change the document you retrieve. Use
[`th search-highlighted`](docs/cli.md#highlight-matches) to get excerpts and
hits from one snapshot. See the [CLI guide](docs/cli.md) for more examples.

## Search features

| Task | Guides |
| --- | --- |
| Rank text and handle typos | [Query syntax](docs/query.md) · [BM25](docs/scoring.md) · [Suggestions](docs/suggestions.md) |
| Filter records and count groups | [Typed fields](docs/schema.md) · [JSON paths](docs/json-fields.md) · [Facets](docs/facet-collector.md) · [Aggregations](docs/aggregation-tree.md) |
| Find and cite a passage | [Passages](docs/passages.md) · [Conversation search](docs/conversations.md) |
| Combine text and vectors | [Hybrid search](docs/hybrid.md) · [Local encoders](docs/lsa.md) · [HNSW](docs/ann.md) |
| Keep an index up to date | [Writers](docs/writer.md) · [Reader refresh](docs/live-readers.md) · [Maintenance](docs/maintenance.md) |

## Index compatibility and recovery

Tallyho is experimental. Keep the source data so you can rebuild.
It uses its [own index format](docs/format-v3.md) and cannot open Tantivy
indexes. Read [compatibility and upgrades](docs/compatibility.md) before
sharing an index across versions.

Use a dedicated, trusted directory. Even fields hidden from results can
remain on disk. Tallyho provides neither encryption nor secure erasure.
Keep backups outside the index. If a commit returns `Uncertain`, reopen
the index and check its generation and application checkpoint before
retrying. See [transactions](docs/transactions.md) and [recovery](docs/garbage-collection.md).

## Build and test

The [Nix build](default.nix) pins [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25)
through [blood-nix v0.6.0](nix/blood.nix). On Linux it produces a static
`th` binary that runs without Nix or Blood. The x86-64 compiler requires
x86-64-v3; the CLI targets a generic CPU. To cross-compile for ARM64 on
Linux, pass `--argstr target aarch64-linux`. See [build targets](docs/compatibility.md#build-targets)
for experimental macOS support.

The default build runs the engine tests, checks and lint. To also run the
example, CLI integration tests and benchmark checks:

```sh
nix-build checks.nix --no-out-link
```

See [development and testing](docs/README.md#development-and-testing)
for the source layout and independent comparisons.

## License

[MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for
included algorithms and data.
