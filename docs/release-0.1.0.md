# Tallyho 0.1.0 release candidate

**25 December 2026 · Historical build notes**

Tallyho embeds full-text search in a Blood application. You can also use
the `th` JSON CLI from another language. Both run without a server. Start
with the [working examples](../README.md#try-it) or the
[API guide](contracts.md). The measured source revision is
`5f14bb2825560a93493347d646047bfd771c9abf`.

Use this candidate for evaluation with data you can reindex. The API and
file format can change. This candidate had no package or tag. The current source uses the
[MIT license](../LICENSE). See the [third-party notices](../THIRD_PARTY_NOTICES.md)
for included materials.

## What you can do

- **Index and update.** Store documents by stable ID, or
  [append](writer.md#append-independent-documents) with generated IDs.
  Publish replacements, deletes and an application checkpoint in
  [one transaction](transactions.md). Readers keep their original snapshot
  across commits and [compaction](maintenance.md).
- **Describe fields.** Start without a schema or declare [typed fields](typed-index.md),
  repeated values, facets, [JSON paths](typed-json-design.md) and
  [fast fields](fast-fields.md). Configure analyzers per field, including
  [five Snowball stemmers](analyzer-compatibility.md), stopwords, synonyms,
  n-grams and ordered filters.
- **Search and rank.** Combine [Boolean clauses](query.md), phrases, fuzzy
  prefixes, regexes and typed ranges. Rank with BM25, [exact typed terms](exact-score.md),
  recency or a [numeric weight](weight.md). Inspect [scores](relevance.md),
  highlight [passages](passages.md), sort and [page](collectors.md).
- **Summarize.** Collect [metrics](analytics.md), [nested buckets](aggregation-tree.md),
  facets and projected top hits. [Page through composite keys](composite.md),
  reduce shard results or [collect a page and aggregations together](multi-collect.md).

## Before using an existing index

Tallyho has its own [storage format](format-v3.md). To move from Tantivy,
reindex the original documents into a separate directory. Readers support
legacy Tallyho formats 1 and 2. New writes choose the format from the
schema and analyzer; fast JSON fields select format 11. Compaction rewrites
the selected live rows. Back up the entire index before changing writers.

Reuse an open reader and call `reload_if_changed` between requests. A
long-lived reader retains its mappings, including files removed by a merge.
In-memory indexes are immutable snapshots. Changes to the schema or the
effective analyzer require reindexing. Keep the directory private:
`stored: false` can leave indexed content on disk. Check the
[size limits and failure modes](contracts.md#limits-and-failures) before
ingestion. After `Uncertain`, reopen and reconcile the checkpoint before retrying.

## Where Tantivy behavior differs

The [comparisons](conformance.md) cover selected features of Tantivy 0.26.2.
Some compare the same operation directly, some translate a request or derive
expected results from stored values, and others check a known difference.
Passing the suite does not establish interchangeable behavior.

- [Scoring](scoring.md) uses live statistics and exact field lengths by
  default. `tantivy_stats` and `tantivy_norms` are independent switches.
  Ties and floating-point rounding can change page boundaries. Boolean
  expressions involving wildcards can score differently.
- [Repeated fields](typed-conformance.md) sort by the minimum ascending and
  maximum descending. Use `mode: "first"` for the first value. Range and
  histogram buckets count each document once by default; `count_values`
  counts occurrences. [Composite](composite.md) buckets deduplicate keys
  per document and use their own cursors.
- [JSON](json-conformance.md) paths use explicit keys and scalar domains.
  Dots in keys stay literal and date strings stay strings. Phrases stay
  inside one string unless you opt into [shared positions](json-lexical.md#positions-across-strings).
  Direct parity for [positive JSON phrase slop](json-score-conformance.md#positive-slop-and-value-boundaries)
  remains unverified. [IPv4 and mapped IPv6](schema.md) stay distinct.
- [Empty metrics](extended-stats.md#differences-from-tantivy) can omit a
  row. Terms buckets lack Tantivy's include/exclude filters and do not
  enumerate unused terms. [Cardinality and percentiles](analytics.md#limit-exact-metrics)
  retain exact keys and samples within explicit limits.

## Validation

The Linux x86-64 build used Blood 0.0.19 and `--release --opt 3`. The Nix
CLI matched the independent release build byte for byte. `blood check` and
`blood lint` completed; lint reported advisory findings.

| Check | Result on the candidate |
| --- | --- |
| Native release tests | 1,126 ordinary tests and 2 [storage-limit tests](transactions.md#exercise-the-hard-limits) passed; none skipped or refused |
| CLI and persistence | 280 oracle pages, 140 search/top pairs, 9 fast-resume reference pages, legacy migration, corruption, recovery and concurrent access passed |
| Tantivy comparisons | 23 scripts passed, including 336 general cases, 792 recording-option cases, 224 exact typed scores and explanations, 125 regex slop queries and 62 composite pages |
| Analyzer stress | 1,126,522 stem comparisons with zero mismatches; 18 ordered filter chains, 13 stopword presets and 24 compound cases |

The [five-trial report and data](benchmarks/0.1.0.md) cover construction,
reader opening, warm search and memory. On 100,000 short documents the
Tallyho writer finished sooner, while opening and most searches took longer
than with the Tantivy Python binding. On 2,000 long documents the Tallyho
index was smaller and took longer to build.

## Reproduce the checks

In the current checkout, run `nix-build --no-out-link` from the repository
root to test the engine and build [the CLI](../default.nix). Run
`nix-build checks.nix --no-out-link` to [include the benchmark](../checks.nix)
and run the Python oracle, expression, recovery and CLI suites. Neither
command requires Tantivy.

For the independent native tests and optional comparisons, prepare a
disposable [benchmark workspace](benchmark.md#prepare-the-workspace) and
set `TANTIVY_PATH` as described there. Run the [hard-limit tests](transactions.md#exercise-the-hard-limits)
separately after the ordinary tests.

```sh
set -eu
blood test tallyho/*_tests.blood bench/*_tests.blood --engine native --release --timeout 100
for test in tests/conformance.py tests/*_conformance.py; do
  if [ "$test" = tests/analyzer_conformance.py ]; then
    python3 -ISB "$test" ./th --binding "$TANTIVY_PATH" --stress --filters
  else
    python3 -ISB "$test" ./th --binding "$TANTIVY_PATH"
  fi
done
```

### Legacy migration

The original migration test used two pre-repository writers, available
only in local archives. The [current instructions](compatibility.md#reproduce-the-migration-checks)
cover the published revisions and explain how to supply the earlier writers.
