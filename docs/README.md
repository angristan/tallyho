# Tallyho documentation

[Run the quickstart](../examples/quickstart/README.md) to create an index,
replace a document and reload the reader. For an existing index, check
[compatibility and upgrades](compatibility.md) before writing to it.

[Blood API](contracts.md) · [CLI](cli.md) · [Benchmarks](benchmarks/README.md)

## Build an index

- [Choose field types](fields/schema.md) and decide which values to store,
  index or expose as [fast columns](fields/fast-fields.md). A [typed index](fields/typed-index.md)
  enforces those choices across commits.
- [Import JSON](fields/import-json.md) or [query paths in a JSON field](fields/json-fields.md).
  Use [fast paths](fields/json-fast.md) for sorting and aggregation.
- [Configure text analysis](analysis/analysis.md), [choose an analyzer per field](analysis/field-analysis.md)
  and [control what postings record](fields/text-options.md).
- [Buffer writes](indexing/writer.md), [commit a batch with a checkpoint](indexing/transactions.md)
  and [refresh a reader](indexing/live-readers.md).

## Search and present results

| Task | Guides |
| --- | --- |
| Parse a query | [Syntax](search/syntax.md), [typed values](search/typed-parse.md), [index analyzers](search/index-parse.md) |
| Match text | [Terms, wildcards and fuzzy matches](search/term-matching.md), [phrases and slop](search/phrases.md), [suggestions](results/suggestions.md) |
| Rank and inspect hits | [BM25 and numeric weights](search/scoring.md), [explanations and relevance](results/relevance.md), [terms and postings](results/inspect.md) |
| Return a page | [Collectors](results/collectors.md), [sorting](results/sorted.md), [passages and highlights](results/passages.md) |
| Summarize hits | [Facets](aggregation/facets.md), [aggregations](aggregation/overview.md), [named trees](aggregation/trees.md), [composite pages](aggregation/composite.md) |
| Search with vectors | [Exact and hybrid search](retrieval/hybrid.md), [HNSW](retrieval/ann.md), [local text encoders](retrieval/lsa.md) |
| Find an answer | [Short notes](retrieval/hybrid.md#search-short-notes-without-a-vector), [conversation excerpts and citations](retrieval/conversations.md) |

## Operate a local index

Keep the source data and use a dedicated directory on a [trusted local
filesystem](compatibility.md#operational-limits). Readers need read access
to `LOCK`; writers need write access. Leave mapped files intact. Hidden
fields can remain on disk. Tallyho provides neither encryption nor secure erasure.

After `Uncertain`, [reopen and check the generation and checkpoint](indexing/transactions.md#publication-and-recovery)
before retrying. [Maintenance](indexing/maintenance.md) covers compaction and
`th gc INDEX` for unreferenced segments. Keep backups outside the index.

A projected document must fit in 16 MiB before compression. Each framed
segment can occupy up to 256 MiB. The manifest header and framing must fit
in 1 MiB; [inline frames and packs](storage/format.md#inline-frames-and-packs)
can bring `CURRENT` to 2,240 KiB. Large queries and merges need additional
memory. Old mappings can hold disk space until readers close.

## Development and testing

From the repository root, `nix-build --no-out-link` runs the library tests
and builds `th`. Run `nix-build checks.nix --no-out-link` for the full suite.
[CI](../.github/workflows/ci.yml) runs three jobs on Linux x86-64 and
repeats the static CLI integration tests on a native Linux ARM64 runner.
Pushes and pull requests run all four jobs. The weekly and manual runs
also [check migrations](compatibility.md#reproduce-the-migration-checks)
against five earlier writers on x86-64. To repeat one job locally:

- `nix-build checks.nix -A ci.tests --no-out-link` runs the library and benchmark
  tests. On Linux x86-64, this job uses `BLOOD_QUERY_V2_COLD=1` so Blood 0.0.28
  links one test binary per package in the fresh workspace.
- `nix-build checks.nix -A ci.integration --no-out-link` builds the static CLI
  in release mode and runs the CLI integration tests.
- `nix-build checks.nix -A ci.checks --no-out-link` runs `blood check` and
  `blood lint` on all three packages and builds the benchmark driver in release
  mode. It builds the [quickstart](../examples/quickstart/default.nix) from a
  local Git mirror of the proposed library and checks its output and cleanup.

`-A tests` runs the same tests without forcing cold mode. `-A integration`
covers both `ci.integration` and `ci.checks`, with one workspace for both
release builds. To check the quickstart on its own, run
`nix-build examples/quickstart -A tests.output --no-out-link`.

With Blood 0.0.28, run `blood pkg fetch` from the repository root. To work
offline with Nix, run these tests inside the [temporary workspace setup](benchmarks/methods/search.md#run-blood-directly)
before it removes the package cache. Select a directory or a `*_tests.blood` file:

```sh
blood test tallyho/phrase/
blood test tallyho/search/scoring_tests.blood
```

The [library](../tallyho/) is one Blood package. Keep tests beside the code
they cover. For a change that spans directories, run `blood test tallyho/ bench/`
and `blood check tallyho cli bench`. The [Nix workspace](../nix/workspace.nix)
shows which sources each build includes.

After an edit, run `BLOOD_NO_VERDICT_CACHE=1 blood test tallyho/ bench/` in
the same workspace to reuse compiled code while rerunning every test.

The daily [Blood release check](../.github/workflows/blood-release.yml)
fails when the pinned version differs from the latest stable release.
Review the migration notes before changing the pin. The check has read-only
access and runs separately from CI.

When changing the Blood pin, update [the workspace](../workspace.blood)
and [Nix recipe](../nix/blood.nix) together and run `blood pkg update`.
CI caches Blood and its sealed standard library together. Each job verifies
the export before importing it. If the cache is missing or fails verification,
Nix builds Blood from the pinned inputs. Only the integration job on a push
to `main` can save a verified export.

After a toolchain change, set `BLOOD_EXPORT_SHA256` in the
[workflow](../.github/workflows/ci.yml) to the digest from a clean Linux
x86-64-v3 build:

```sh
blood=$(nix-build pkgs.nix -A blood.unwrapped --no-out-link --cores 4)
nix-store --export "$blood" | sha256sum
```

GitHub caches are immutable. If an entry fails verification with unchanged
inputs, investigate the mismatch and bump the `blood-v1-` key prefix to
rebuild the cache. Keep the verified digest pinned.

Keep compiler workarounds beside the affected code, with the upstream
issue, any fix and the check that allows removal. Find them with
`rg 'anomalyco/blood/(issues|pull)|view_escapes' tallyho bench nix tests`
and repeat those checks with the new compiler.

| Start in | Follow the implementation |
| --- | --- |
| [Fields](../tallyho/fields/), [analysis](../tallyho/analysis/), [JSON](../tallyho/json/) | [Building a segment](storage/builder.md) |
| [Writers](../tallyho/writer/), [snapshots](../tallyho/index/), [storage](../tallyho/storage/) | [Manifest and segment formats](storage/format.md), [flat](storage/flat.md) and [packed](storage/packed.md) layouts |
| [Planning](../tallyho/query/), [postings](../tallyho/postings/), [phrases](../tallyho/phrase/), [search](../tallyho/search/) | [Query execution](search/execution.md), [nested queries](search/nested-execution.md), [cached impacts](search/impact.md) |
| [Results](../tallyho/results/), [aggregations](../tallyho/aggregation/), [metrics](../tallyho/metrics/) | [Combined collection](aggregation/multi-collect.md) and [shard reduction](aggregation/trees.md#combining-shards) |
| [Vectors](../tallyho/vectors/), [answer retrieval](../tallyho/retrieval/) | [Standalone graph](retrieval/hnsw.md) and [evidence selection](retrieval/conversations.md#read-the-evidence) |

Use [synthetic comparisons](testing/conformance.md) to check agreement with Tantivy
and [stress tests](testing/stress.md) for publication and recovery. The [drivers](../bench/)
and [benchmark methods](benchmarks/README.md#reproduce-a-workload) describe
the optional datasets and dependencies. Keep a feature’s examples, limits
and validation together in its guide.

The [original design](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/design.md), [mapped snapshot proposal](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/design-v2.md)
and [extension plan](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/extensions.md) are preserved in Git history.
