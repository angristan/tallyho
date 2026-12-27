# <img src="docs/brand/tallyho.svg" width="352" alt="Tallyho">

Tallyho is an experimental embedded search library in Blood. Index documents
by stable ID, search with BM25 and fetch a preview from the same snapshot.
Readers keep their view across updates, deletes and compaction. The `th`
CLI exposes the engine through JSON and needs no running service.

Keep the original data so you can rebuild. Tallyho uses its own
[formats 1–11](docs/format-v3.md) and cannot read Tantivy indexes.
[Conformance tests](docs/conformance.md) compare selected behaviors.

[Try the CLI](#try-it) · [Embed in Blood](#embed-the-library) ·
[Choose a feature](#choose-a-feature) · [Upgrade an index](docs/compatibility.md)

### Changes in 0.16

- **[Open an edited index](docs/benchmarks/parity-016.md).** Compact
  base segments share a bitmap of hidden rows across lookups, scoring
  and field statistics. After 100 small updates to 10 million documents,
  opening a serial reader allocated 5.9 MB on the heap, down from
  15.9 MB. On the Linux host, opening and returning 33 hits with
  an exact count took **29.98 ms**, down from **58.21 ms**.
  `open_index_parallel` and `search_parallel` with eight workers
  brought that to **20.06 ms**. The same change took **114.14 →
  90.34 → 69.59 ms** in the offline VM with Blood 0.0.25.
- **[Check postings in parallel](docs/execution.md#parallel-counted-or).**
  On that common term, eight workers reduced the host's median
  [warm p99](docs/benchmarks/parity-016.md#how-much-did-the-slowest-searches-vary)
  from 3.99 to 2.31 ms with a count. Process CPU time roughly doubled.
  `top_k_parallel` keeps ranking on the caller. Tantivy was still
  faster at returning those 33 hits without a count.
- **[Refresh while serving the old view](docs/benchmarks/foreground-016.md).**
  Use `try_check_reader` to skip a busy lease, or `with_reload` to
  queue a refresh on a worker. In 72 paired write bursts, queuing cut
  the median p95 age of the served view from 271 to 13 ms. It also
  reduced read throughput in 67 pairs. A queued refresh can wait for
  a writer when the caller joins.
- **[Find a supporting reply](docs/benchmarks/retrieval-016.md).**
  With lexical search alone, `support_clauses` and `EvidenceIntent.Support`
  put the answering exchange first on 59 of 140 fictional questions,
  up from 55. Offering a second citation covered 84, up from 72.
  On short notes, the same policy recommended fewer correct answers
  and had lower precision. `Auto` remains the default.

**No index rebuild is needed from 0.15.** Recompile embedded callers
and check the [API changes](docs/compatibility.md). See the
[validation results](docs/benchmarks/validation-016.md) for platform
limits, [public rankings](docs/benchmarks/public-016.md) and
[Tantivy comparisons](docs/benchmarks/parity-016.md#complete-rankings).

<details>
<summary>Earlier measurements</summary>

### Changes in 0.15

- **[Serve reads during a durable commit](docs/benchmarks/foreground-015.md).**
  Use `with_commit` or `with_writer_commit` on a task pool and keep
  the current reader available. With a 4.535-second delay added to
  one sync, the host completed 263–275 searches and stored lookups
  while the commit was pending. The workload rotated through four
  queries, including an OR over four common terms.
  A synchronous write still took up to 4.883 seconds
  in a separate replay. Check the joined result before acknowledging.
- **[Search deeper pages and count broad queries](docs/benchmarks/parity-015.md).**
  Single terms can reuse per-segment score bounds past the first 32
  hits. `search_parallel` can count a broad OR on disjoint ID ranges.
  On an updated 10M index a frequent term's top 33 fell from 23.07
  to 3.41 ms, still behind Tantivy's 0.74 ms. [Opt-in reuse](docs/impact.md#reusing-a-validated-summary)
  took 0.20 ms on the same warm files and can defer corruption checks.
  The collectors reproduced the 0.14 scores across 552 query lists.
  Against Tantivy, all 230 canonical top-20 lists agreed, with
  [differences deeper in the ranking](docs/benchmarks/parity-015.md#complete-rankings).
- **[Decide when to show an answer](docs/benchmarks/retrieval-015.md).**
  On 128 fictional questions with pretrained vectors, `AnswerType`
  kept all 58 correct returns and cut false returns from nine to four.
  It left model-free note decisions unchanged. The option can also
  [choose a different reply](docs/benchmarks/retrieval-015.md#conversations)
  within the same conversation. `Auto` remains the default.
- **[Open a large cache](docs/packed.md#decode-projected-segments-in-parallel).**
  `open_projected_parallel` can decode independent segment directories
  together. `try_open_projected_parallel` lets an interactive caller
  retry when a writer holds the lock.

See [0.15 validation](docs/benchmarks/validation-015.md) for public
retrieval controls, compiler checks and platform limits.

The 0.14 studies cover:

- [Retrieval](docs/benchmarks/retrieval-014.md). On 112 fictional
  questions, lexical search with question clauses and `Expanded`
  evidence found the right reply first 57 times, up from 46. On longer
  conversations that rose from 40 to 53. For pretrained vectors, keep
  the original clauses and `Auto`: `Expanded` lost five first replies
  on the longer set. On [five public collections](docs/benchmarks/public-014.md),
  question clauses improved recall at 100 on four but improved nDCG at
  10 only on NFCorpus.
- [Opening an ANN reader](docs/benchmarks/ann-014.md). On the Linux
  host with Blood 0.0.23, eight workers opened a million vectors on
  warm files in 1.98 s, down from 5.44 s. A matching trusted save
  receipt brought that to 1.46 s. The [Blood 0.0.24 VM replay](docs/benchmarks/ann-014.md#replay-with-blood-0024)
  missed the two-second receipt target even with the files in RAM.
  A smaller graph used more peak memory with the parallel opener.
- [BM25 and Tantivy](docs/benchmarks/parity-014.md). With single-precision
  scoring and matched settings, strict rank reversals fell from 44,594
  to zero on the ten-million-document corpus. Different token totals
  still changed rankings on compacted tickets. Default Tallyho had
  lower medians in 25 of 30 [top-only timing comparisons](docs/benchmarks/parity-014.md#the-full-workload-against-native-tantivy)
  on the host. Tantivy was faster at returning deeper pages for a
  frequent term. For immutable snapshots, see the trade-off in
  [reusing impact summaries](docs/impact.md#reusing-a-validated-summary).

See [0.14 validation](docs/benchmarks/validation-014.md) for the earlier
platform checks.

The [0.13 study](docs/benchmarks/performance-013.md) compares search
and writes with 0.12. After 100 small commits on ten million documents,
repeated top-20 searches took 3.510 → 0.245 ms for a rare term and
12.089 → 5.545 ms for a common one. First calls cost more. Reusing a
buffered writer saved work, but durable commits still stalled in
filesystem syncs. Versions 0.13 through 0.16 keep the 0.12 index formats.

Two studies compare 0.12 with 0.11:

- [Finding an answer](docs/benchmarks/retrieval-012.md). With pretrained
  vectors, the optional `Auto` preference put the answering exchange
  first on 73 of 96 fictional questions, up from 69. Returning a second
  match covered 79 in both versions. On short notes, 64 of the 71 answers
  that passed the new confidence check were correct. The study also
  compares ranking methods on FiQA and SciDocs.
- [Search, updates and reopening](docs/benchmarks/performance-012.md).
  On ten million documents, 100 small commits wrote 621 KB, down from
  3.18 MB. With four queries between commits, the 99th percentile
  of commit time rose from 52 to 249 ms. The study also measures how
  long it takes to open a million-vector index and where single-precision
  BM25 agrees with Tantivy.

Earlier studies cover [0.11 graph updates](docs/benchmarks/ann-011.md),
[0.11 compaction and writes](docs/benchmarks/performance-011.md),
[0.10 retrieval](docs/benchmarks/retrieval-010.md),
[0.10 filtered search](docs/benchmarks/performance-010.md),
[0.9 updates](docs/benchmarks/performance-09.md),
[cold reads](docs/benchmarks/cold-09.md), [million-vector search](docs/benchmarks/ann-09.md),
[static lexical workloads](docs/benchmarks/performance-08.md) and
[full and quantized graphs](docs/benchmarks/ann-08.md).

</details>

**Upgrading an existing index?** Read
[compatibility and upgrades](docs/compatibility.md) before writing.
If upgrading from 0.11 or earlier, update all readers and writers first.
Since 0.11 a
[small commit](docs/transactions.md#small-commits) can put segments
inside `CURRENT` or an immutable pack. Since 0.12 the writer can
compress inline segments. A 0.11 reader refuses a compressed manifest.
An ordinary commit or compaction can select an [ordered](docs/flat.md)
or [packed multi-field](docs/packed.md) layout that older builds reject.
Eligible multi-field segments with at least 1,024 rows can use a
[memory-mapped directory](docs/packed.md#mapped-rectangular-core) and
[position dictionaries](docs/blocks.md#position-dictionaries).
The latter require 0.8, even to append to the index. Version 0.9 keeps
the 0.8 formats. Its [adaptive vector search](docs/ann.md#large-quantized-graphs)
can return different approximate neighbors on the same saved graph.
New 0.10 conversation indexes use [passage catalog version 2](docs/conversations.md#read-the-evidence).
Existing conversation indexes keep version 1 on update.
For [grouped tags and numeric exclusions](docs/query.md#global-filters),
use a 0.7 or newer query client even on older files. The 0.6 CLI ignores
`tag_filters` and treats an excluded numeric range as an inclusion.

## Try it

Run this script from the repository root with Nix. The [default build](default.nix)
uses [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25)
from [grisetio/blood-nix at 1184c384](nix/blood.nix) with [pinned nixpkgs](pkgs.nix).
It copies `regex` and `verify` from the compiler’s source, runs the native
tests, checks and lint, then builds the CLI and benchmark in release mode.
The output contains `bin/th` and the
[third-party notices](THIRD_PARTY_NOTICES.md) under `share/doc/tallyho`.
On Linux, `th` is a static musl executable for a generic CPU. An x86-64
**build host** needs x86-64-v3 to run the compiler. To build for ARM64
on Linux, pass `--argstr target aarch64-linux`. See
[build targets and portability](docs/compatibility.md#build-targets)
for size options, CPU checks and the experimental macOS targets.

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
  {"id":"a","text":[{"name":"title","value":"Database migration"}],
   "tags":[{"name":"team","value":"infra"}],"numbers":[{"name":"priority","value":8}]},
  {"id":"b","text":[{"name":"title","value":"Database backups"}]}
]}
JSON

"$th" query "$idx" '+title:database -backups'
"$th" query "$idx" '"database migration"'
"$th" query "$idx" 'migart~*'
"$th" get "$idx" a

# Filter, sort and page using a JSON Query.
"$th" search "$idx" <<'JSON'
{"clauses":[{"text":"database","boost":2}],
 "tag_filters":[{"name":"team","include":["infra","storage"],"exclude":["draft"]}],
 "ranges":[{"name":"priority","low":5,"high":10}],
 "sort":"priority","offset":0,"limit":10}
JSON
echo '{"deletes":["b"]}' | "$th" commit "$idx"
"$th" compact "$idx"
"$th" stats "$idx"
"$th" verify "$idx"
)
```

Each text query returns `a`. Plain words are alternatives. `+` requires a
clause, `-` excludes it and `*` matches a prefix. `~*` permits one edit
against a prefix, including the transposition in `migart`. The default
analyzer splits on non-alphanumeric characters and lowercases words.

`search` returns the generation, exact `total` and `hits`. The JSON request
above matches only `a`. The [tag filter](docs/query.md#global-filters)
accepts either team and vetoes a document carrying the `draft` tag.
Use a 0.7 or newer CLI: 0.6 ignores `tag_filters`.
A zero limit keeps the total and returns no hits.
Numeric sorting defaults to descending with missing values last, then score
and ascending ID. `th top` returns just the hits. See the [CLI guide](docs/cli.md)
for request shapes and streaming commands.

Use [`th import-json`](docs/import-json.md) to map an object's top-level
keys to typed fields. For nested objects, see the
[JSON path example](docs/cli.md#search-and-read-json-paths).
Index a `Json` field to rank [terms and phrases](docs/json-scoring.md)
at a path. Set `fast: true` on that field to [read, stream and summarize
values](docs/json-fast.md), [filter by range](docs/json-fast-range.md),
[aggregate a path](docs/json-fast.md#aggregate-an-exact-path)
or [sort by them](docs/sorted.md). This selects
format 11 even if you disable indexing on the field.

## Embed the library

Use the [workspace](workspace.blood) and [CLI package](cli/package.blood)
as templates. Include `tallyho` and its `regex` dependency, and declare
`Dep { name: "tallyho", caps: [.Fs, .Scheduler] }` in the application.
For `blood test`, also include `pkg/verify` in the workspace: `regex`
declares it as a test dependency. A transient search needs no filesystem
service:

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

For persistence, use `commit(root, batch)?` and `open_index(root)?`.
Replacing an ID replaces the whole document. Close every reader, including
in-memory readers, as above. Reuse it for `search` and `get`, then call
`reload_if_changed(root, mut index)?` between requests. For automatic
refresh or a mutable in-memory index, see [live readers](docs/live-readers.md).
Each CLI command opens its own snapshot. To avoid waiting for a writer,
[try a nonblocking reload](docs/live-readers.md#skip-a-contended-reload).
Keep using the pinned view on `.Busy`. If writers keep winning the
lock, [queue a reload](docs/live-readers.md#serve-the-old-view-while-preparing-a-reload)
while serving the old view. The call waits for the reload before returning.
If the application also uses
an ANN graph, [refresh it](docs/ann.md) after writes. Applications that
can retain a trusted [checkpoint](docs/ann.md#reuse-a-verified-pair)
can also speed up reopening a saved graph. Interactive callers can
[cancel superseded searches](docs/custom.md#cancel-a-search).
See the [API guide](docs/contracts.md)
for a persistent example, failure handling and limits.

## Choose a feature

- **Indexing:** [typed indexes](docs/typed-index.md), [repeated text](docs/repeated-text.md),
  [field analyzers](docs/field-analysis.md), [named analyzers](docs/analyzer-registry.md),
  [ordered filters and phrase aliases](docs/ordered-filters.md),
  [stopword presets](docs/stopwords.md),
  [recording options and field norms](docs/text-options.md),
  [text posting benchmark](docs/text-benchmark.md), [fast fields](docs/fast-fields.md)
  and [registered JSON paths](docs/typed-json-design.md).
  Opt into [dot expansion and date inference](docs/json-compatibility.md)
  or [IPv4-mapped IPv6 keys](docs/ip-compatibility.md) when defining a schema.
  [Compare flat and JSON storage](docs/json-study.md) on the same data.
- **Queries:** [Boolean groups, ranges, boosts, regex and phrases](docs/query.md),
  [fuzzy matching](docs/distance.md), [typed parsing with the index](docs/index-parse.md),
  [fast ranges and presence tests](docs/parse-operators.md), [expansion limits](docs/expansion.md)
  and [scoring](docs/scoring.md). Rank by [exact typed term rarity](docs/exact-score.md)
  or [a numeric signal](docs/weight.md). Find [similar documents](docs/relevance.md#finding-similar-documents)
  from an indexed ID or external text. [Suggest completions](docs/suggestions.md)
  or [repair misspellings](docs/relevance.md#typo-tolerant-bm25-for-natural-language-queries).
  See [judged retrieval results](docs/relevance.md#measured-quality) on
  Cranfield and SciFact. Enable
  [Tantivy Boolean parsing and wildcard scores](docs/boolean-compatibility.md)
  independently of scoring and phrase options. See
  [parallel counted OR](docs/execution.md#parallel-counted-or) and
  [cached impacts on immutable maps](docs/impact.md#reusing-a-validated-summary).
- **Short questions:** [build lexical clauses and check an answer](docs/hybrid.md#search-short-notes-without-a-vector)
  or [fit a lexical sketch](docs/lsa.md#try-a-lexical-sketch). Both work
  offline. Keep the list available when the engine abstains.
- **Semantic search:** [train a local text encoder](docs/lsa.md) on your
  corpus or supply your own [dense embeddings](docs/hybrid.md). Search
  by exact cosine similarity, use a [full or quantized HNSW graph](docs/ann.md)
  for approximate neighbors, or [combine ranks or normalized scores](docs/hybrid.md#ranking-and-filters).
  Optionally [prefer an exact code or decision](docs/hybrid.md#prefer-a-code-or-decision)
  and [assess the first answer](docs/hybrid.md#decide-whether-to-show-an-answer).
  Choose [F64, F32 or scaled I8 storage](docs/hybrid.md#coordinate-precision)
  independently of the graph. Compare [pretrained embeddings, lexical
  and hybrid search](docs/benchmarks/recall.md) and
  [ANN recall, latency and reader memory](docs/ann-benchmark.md).
- **Long conversations:** [index and search individual exchanges](docs/conversations.md).
  Return one hit per conversation with original message IDs, byte ranges
  and nearby context. Compare [whole conversations with passages](docs/benchmarks/retrieval-014.md#conversations-the-right-source-can-cite-the-wrong-exchange)
  and see [which reply the first citation selects](docs/benchmarks/retrieval-016.md#conversation-citations)
  on synthetic bilingual histories.
- **Results:** [collectors](docs/collectors.md), [sorting](docs/sorted.md),
  [passages](docs/passages.md), [highlighted pages](docs/highlighted.md)
  and [facets](docs/facet-collector.md).
  [Rank across snapshots](docs/combined.md) using shared BM25 statistics.
- **Inspection:** [live terms and postings](docs/inspect.md),
  [prefix suggestions and batch reads](docs/inspection-compatibility.md)
  and [document term vectors](docs/terms.md).
- **Analytics:** [named aggregation trees](docs/aggregation-tree.md) with
  [paged hits per bucket](docs/tree-hit-pages.md), [composite bucket pagination](docs/composite.md),
  [terms summaries](docs/terms-metadata.md),
  [value counts](docs/value-count.md), [exact metric limits](docs/analytics.md#limit-exact-metrics),
  [missing values](docs/metric-missing.md)
  and [extended statistics](docs/extended-stats.md).
  [Filter terms and include empty buckets or metrics](docs/aggregation-compatibility.md).
  [Collect hits and aggregations together](docs/multi-collect.md).
- **Storage:** [buffered writes and retries](docs/writer.md),
  [reading during a commit](docs/writer.md#read-while-a-commit-runs),
  [refreshing while writers compete](docs/contention.md),
  [ordered postings and mapped lengths](docs/flat.md),
  [packed fields](docs/packed.md), [parallel projected readers](docs/packed.md#decode-projected-segments-in-parallel),
  [appending documents with generated IDs](docs/writer.md#append-independent-documents),
  [writer limits](docs/writer.md#choosing-limits), [atomic transactions](docs/transactions.md),
  [deletes with pending writes](docs/ordered-delete.md), [maintenance](docs/maintenance.md),
  [automatic merges during ingestion](docs/automatic-maintenance.md),
  [stored-record benchmark](docs/storage-bench.md), [reader refresh benchmark](docs/lifecycle.md)
  and [design history](docs/design.md).

## Operate a local index

Use a dedicated, trusted directory under an existing parent. Readers need
read access to `LOCK`. Writers need write access. Leave mapped files intact. Even fields
hidden from retrieval may remain on disk. There is no encryption or secure
erasure. After `Uncertain`, reopen and check the generation and application
checkpoint before retrying. A crash can leave unreferenced files.
Use [`th gc INDEX`](docs/garbage-collection.md) to verify and remove
orphaned segments. Keep backups outside the index directory. See the
[concurrency and crash tests](docs/stress.md) for the failure cases covered.

A projected document must fit in 16 MiB before compression. Framed segments
are limited to 256 MiB each. The manifest header and its framing must
fit in 1 MiB; [inline frames and pack references](docs/format-v3.md#inline-frames-and-packs)
can bring `CURRENT` to 2,240 KiB. Disk commits and
compaction can split their output across segments. Readers map files and
keep metadata in memory. Large queries and merges need additional memory,
and old maps can hold disk space until readers close.

## Run the integration checks

```sh
nix-build checks.nix --no-out-link
```

[checks.nix](checks.nix) uses the built `th` for the Python oracle,
expression, recovery and CLI tests. Comparisons with external engines are
separate. See [conformance](docs/conformance.md) for their scope and
[persistent search benchmarks](docs/benchmark.md) for the native Rust
and Python binding comparisons. The native
[session search benchmark](docs/nested-execution.md#reproduce-the-session-search-benchmark)
checks nested exact, fuzzy and directory queries against exhaustive search.
