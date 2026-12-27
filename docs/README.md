# Tallyho documentation

Start with the [Blood example](../README.md#try-it), [CLI example](../README.md#use-the-cli)
or [library API](contracts.md). Read [compatibility and upgrades](compatibility.md)
before writing an existing index with a new version.

## Development and testing

| Path | Purpose |
| --- | --- |
| [`tallyho/`](../tallyho/) | Blood library and its `*_tests.blood` files |
| [`cli/`](../cli/) | `th` [command guide](cli.md) and [built-in help](../cli/help.blood) |
| [`examples/quickstart/`](../examples/quickstart/) | Standalone Blood application with its own workspace |
| [`bench/`](../bench/) | Native benchmark drivers and tests |
| [`tests/`](../tests/) | Optional CLI oracles, synthetic fixtures and independent comparators |
| [`nix/`](../nix/) | Compiler pin, workspace staging and cross-compilation |
| [`benchmarks/`](benchmarks/README.md) | Results, methodology and archived data |

`nix-build --no-out-link` tests the engine and builds the CLI.
`nix-build checks.nix --no-out-link` also checks the example’s output and
cleanup, tests the benchmark and runs CLI integration tests.
On Linux, `nix-build bench.nix --no-out-link` produces native and static
benchmark executables. See [manual workspace setup](benchmark.md#prepare-the-workspace)
and [test coverage against other engines](conformance.md). External comparison
tools, models and public datasets are optional.

## Choose a feature

- **Indexing:** [typed indexes](typed-index.md), [repeated text](repeated-text.md),
  [field analyzers](field-analysis.md), [named analyzers](analyzer-registry.md),
  [ordered filters and phrase aliases](ordered-filters.md),
  [stopword presets](stopwords.md),
  [recording options and field norms](text-options.md),
  [text posting benchmark](text-benchmark.md), [fast fields](fast-fields.md)
  and [registered JSON paths](typed-json-design.md).
  Opt into [dot expansion and date inference](json-compatibility.md)
  or [IPv4-mapped IPv6 keys](ip-compatibility.md) when defining a schema.
  [Compare flat and JSON storage](json-study.md) on the same data.
- **Queries:** [Boolean groups, ranges, boosts, regex and phrases](query.md),
  [fuzzy matching](distance.md), [typed parsing with the index](index-parse.md),
  [fast ranges and presence tests](parse-operators.md), [expansion limits](expansion.md)
  and [scoring](scoring.md). Rank by [exact typed term rarity](exact-score.md)
  or [a numeric signal](weight.md). Find [similar documents](relevance.md#finding-similar-documents)
  from an indexed ID or external text. [Suggest completions](suggestions.md)
  or [repair misspellings](relevance.md#typo-tolerant-bm25-for-natural-language-queries).
  See [judged retrieval results](relevance.md#measured-quality) on
  Cranfield and SciFact. Enable
  [Tantivy Boolean parsing and wildcard scores](boolean-compatibility.md)
  independently of scoring and phrase options. See
  [parallel counted OR](execution.md#parallel-counted-or) and
  [cached impacts on immutable maps](impact.md#reusing-a-validated-summary).
- **Short questions:** [build lexical clauses and check an answer](hybrid.md#search-short-notes-without-a-vector)
  or [fit a lexical sketch](lsa.md#try-a-lexical-sketch). Both work
  offline. Keep the list available when the engine abstains.
- **Semantic search:** [train a local text encoder](lsa.md) on your
  corpus or supply your own [dense embeddings](hybrid.md). Search
  by exact cosine similarity, use a [full or quantized HNSW graph](ann.md)
  for approximate neighbors, or [combine ranks or normalized scores](hybrid.md#ranking-and-filters).
  Optionally [prefer an exact code or decision](hybrid.md#prefer-a-code-or-decision)
  and [assess the first answer](hybrid.md#decide-whether-to-show-an-answer).
  Choose [F64, F32 or scaled I8 storage](hybrid.md#coordinate-precision)
  independently of the graph. Compare [pretrained embeddings, lexical
  and hybrid search](benchmarks/recall.md) and
  [ANN recall, latency and reader memory](ann-benchmark.md).
- **Long conversations:** [index and search individual exchanges](conversations.md).
  Return one hit per conversation with original message IDs, byte ranges
  and nearby context. Compare [whole conversations with passages](benchmarks/retrieval-014.md#conversations-the-right-source-can-cite-the-wrong-exchange)
  and see [which reply the first citation selects](benchmarks/retrieval-016.md#conversation-citations)
  on synthetic bilingual histories.
- **Results:** [collectors](collectors.md), [sorting](sorted.md),
  [passages](passages.md), [highlighted pages](highlighted.md)
  and [facets](facet-collector.md).
  [Rank across snapshots](combined.md) using shared BM25 statistics.
- **Inspection:** [live terms and postings](inspect.md),
  [prefix suggestions and batch reads](inspection-compatibility.md)
  and [document term vectors](terms.md).
- **Analytics:** [named aggregation trees](aggregation-tree.md) with
  [paged hits per bucket](tree-hit-pages.md), [composite bucket pagination](composite.md),
  [terms summaries](terms-metadata.md),
  [value counts](value-count.md), [exact metric limits](analytics.md#limit-exact-metrics),
  [missing values](metric-missing.md)
  and [extended statistics](extended-stats.md).
  [Filter terms and include empty buckets or metrics](aggregation-compatibility.md).
  [Collect hits and aggregations together](multi-collect.md).
- **Storage:** [buffered writes and retries](writer.md),
  [reading during a commit](writer.md#read-while-a-commit-runs),
  [refreshing while writers compete](contention.md),
  [ordered postings and mapped lengths](flat.md),
  [packed fields](packed.md), [parallel projected readers](packed.md#decode-projected-segments-in-parallel),
  [appending documents with generated IDs](writer.md#append-independent-documents),
  [writer limits](writer.md#choosing-limits), [atomic transactions](transactions.md),
  [deletes with pending writes](ordered-delete.md), [maintenance](maintenance.md),
  [automatic merges during ingestion](automatic-maintenance.md),
  [stored-record benchmark](storage-bench.md), [reader refresh benchmark](lifecycle.md)
  and [design history](design.md).

## Operate a local index

Use a dedicated, trusted directory under an existing parent. Readers need
read access to `LOCK`. Writers need write access. Leave mapped files intact. Even fields
hidden from retrieval may remain on disk. There is no encryption or secure
erasure. After `Uncertain`, reopen and check the generation and application
checkpoint before retrying. A crash can leave unreferenced files.
Use [`th gc INDEX`](garbage-collection.md) to verify and remove
orphaned segments. Keep backups outside the index directory. See the
[concurrency and crash tests](stress.md) for the failure cases covered.

A projected document must fit in 16 MiB before compression. Framed segments
are limited to 256 MiB each. The manifest header and its framing must
fit in 1 MiB; [inline frames and pack references](format-v3.md#inline-frames-and-packs)
can bring `CURRENT` to 2,240 KiB. Disk commits and
compaction can split their output across segments. Readers map files and
keep metadata in memory. Large queries and merges need additional memory,
and old maps can hold disk space until readers close.


## Independent comparisons

See [conformance](conformance.md) for their scope and
[persistent search benchmarks](benchmark.md) for the native Rust
and Python binding comparisons. The native
[session search benchmark](nested-execution.md#reproduce-the-session-search-benchmark)
checks nested exact, fuzzy and directory queries against exhaustive search.
