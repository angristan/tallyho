<p align="center">
  <img src="docs/brand/tallyho.svg" width="221" height="128" alt="">
</p>

<h1 align="center">Tallyho</h1>

<p align="center">
  Embedded full-text and vector search written in <a href="https://github.com/anomalyco/blood">Blood</a>.
</p>

<p align="center">
  <a href="examples/quickstart/README.md">Quickstart</a> ·
  <a href="docs/contracts.md">Library API</a> ·
  <a href="docs/cli.md">CLI</a> ·
  <a href="docs/benchmarks/README.md">Benchmarks</a> ·
  <a href="docs/README.md">Documentation</a>
</p>

Tallyho runs in your process and keeps its index in memory or a local
directory. The `th` command lets other languages query and update the
same on-disk index using JSON.

- **Full-text search.** [BM25](docs/search/scoring.md) ranking, field boosts,
  [Boolean queries](docs/search/syntax.md), phrases, prefixes, regex and fuzzy matching.
- **Structured data.** Filter on [typed fields](docs/fields/schema.md) and
  [JSON paths](docs/fields/json-fields.md), count [facets](docs/aggregation/facets.md)
  and compute [nested aggregations](docs/aggregation/trees.md).
- **Hybrid search.** Combine text rankings with [exact cosine search](docs/retrieval/hybrid.md)
  or [HNSW](docs/retrieval/ann.md) using reciprocal rank fusion. Supply embeddings
  or [train an encoder locally](docs/retrieval/lsa.md).
- **Passage retrieval.** Find the [best excerpt](docs/results/passages.md) in a document
  or [rank conversations](docs/retrieval/conversations.md) by the exchange that matched.

## How it works

**Readers pin a [snapshot](docs/indexing/live-readers.md).** A search, its highlights
and subsequent lookups see the same version of a document until the reader
reloads. Writers publish a batch by atomically replacing the
[`CURRENT` manifest](docs/indexing/transactions.md). An indexer can commit its
position in a change stream alongside the documents it processed.

**Ranking happens at query time.** A [finite-state transducer](docs/storage/postings.md#fielded-term-transducer)
maps field and term pairs to entries in each segment’s inverted index.
For single-term queries on ordered segments, Tallyho can score a
[short list of candidates](docs/search/impact.md) with current BM25 statistics.
If it can’t prove the page is complete, it falls back to the full posting list.

## Search performance

How much does an exact count cost? In this benchmark, the term `w0`
matched 9,683,707 documents after 100 batches of edits to an index built
from 10 million synthetic documents.

| Warm query | Tallyho 0.16 (serial) | Tantivy 0.26.2 |
| --- | ---: | ---: |
| Top 20 with exact count | 3.89 ms | 20.94 ms |
| Top 20 only | 3.75 ms | 0.54 ms |

Each cell is the median of ten per-process medians on an x86-64 Linux VM
with Blood 0.0.25. [Tallyho’s timer](docs/benchmarks/parity-016.md#what-the-timers-cover)
includes query planning and stable ID retrieval. Tantivy’s driver builds
the query and fetches stored IDs outside the timer.

[Full comparison](docs/benchmarks/parity-016.md) ·
[Ranking quality on seven collections](docs/benchmarks/public-016.md)

## Try it

Run the [example](examples/quickstart/README.md) from the repository root
with [Nix](https://nixos.org/download/) on [Linux x86-64-v3 or ARM64](docs/compatibility.md#build-targets):

```sh
out=$(nix-build examples/quickstart --no-out-link) && "$out/bin/quickstart"
```

### Embed the library

With Blood 0.0.30, run this beside your app’s `package.blood`:

```sh
rev=c37412448eb77f560b69fa47fcd801a088f7ef3b
blood pkg add "github:angristan/tallyho@$rev" --path tallyho --caps Fs,Scheduler
```

Commit `package.blood` and `package.lock` to keep the tested revision
and its `regex` dependency. See [in-memory search](examples/quickstart/README.md#embed-the-library)
or the [standalone app](examples/quickstart/app/main.blood) for a disk index.

### Use the CLI

```sh
out=$(nix-build --no-out-link) && "$out/bin/th" --help
```

The [Linux build](default.nix) produces a static binary that runs without
Nix or Blood. See the [CLI example](examples/quickstart/README.md#use-the-cli)
and [test instructions](docs/README.md#development-and-testing).

## Storage and compatibility

Tallyho is experimental. Keep the source data so you can rebuild.
Its [index format](docs/storage/format.md) is incompatible with Tantivy.
Check [compatibility](docs/compatibility.md) before upgrading.

Use a dedicated, trusted directory and keep backups elsewhere. Even fields
hidden from results can remain on disk. Tallyho provides neither encryption
nor secure erasure. If a commit returns `Uncertain`, reopen the index and
check the generation, checkpoint and affected documents before
[retrying](docs/indexing/transactions.md#publication-and-recovery).

## License

[MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for
included algorithms and data.
