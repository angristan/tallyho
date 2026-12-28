# Tallyho benchmark results

Each measurement applies to the revision, machine and workload in its
report. The default build runs tests without downloading datasets or
running benchmarks.

## 0.16

| Question | Report | Data |
| --- | --- | --- |
| What does it cost to open an edited index and return a page? | [Opening and first search](parity-016.md#first-search-on-a-new-reader) | [Timings](parity-016.json), [resources](resources-016.json), [cutoffs](cutoffs-016.json) |
| Where do scores and ranks differ from Tantivy? | [Complete rankings](parity-016.md#complete-rankings) | [Ranks](ranking-016.json), [scores](scoring-016.json), [traversal](traversal-016.json) |
| How fresh are results during writes? | [Concurrent readers and writers](foreground-016.md) | [Writes](foreground-016.json), [maintenance](maintenance-016.json), [contention](contention-016.json), [replay](contention-replay-016.json) |
| Which exchange answers a question? | [Fictional conversations and notes](retrieval-016.md) | [Frozen run](retrieval-016.json), [replay](replay-016.json) |
| How do rankings change across collections? | [Seven public collections](public-016.md) | [Frozen run](public-016.json), [replay](public-replay-016.json) |
| Which platforms and recovery cases were tested? | [Validation](validation-016.md) | [Builds and checks](validation-016.json) |

The [study plan](retrieval-016-plan.md) and [candidate](retrieval-016-candidate.md)
record the decisions made before scoring. The replays report later corrections
separately. `Auto` remains the default for evidence selection. `Support`
improved some citations and lost precision on short notes.

## Reproduce a workload

[Prepare the workspace](methods/search.md#prepare-the-workspace) first.
On Linux, `nix-build bench.nix --no-out-link` builds the native and static
drivers. Each guide describes its inputs, timing boundaries and checks.

- **Search:** [persistent indexes](methods/search.md), [native Tantivy](../../tests/native-tantivy/README.md)
  and [nested queries](../search/nested-execution.md#reproduce-the-session-search-benchmark).
- **Indexing:** [text postings](methods/text.md), [JSON storage](methods/json.md),
  [records and refresh](methods/storage.md) and [concurrent writes](methods/contention.md).
- **Retrieval:** [ANN](methods/ann.md), [passages](methods/passages.md)
  and [judged recall](methods/recall.md).

The synthetic fast-resume consumer checks used an unpublished application
branch. The engine workloads run independently.

## Historical measurements

[Earlier reports, protocols and candidates](https://github.com/angristan/tallyho/tree/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks)
are available at the last revision that kept them together. Start with
[0.15](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/validation-015.md), [0.14](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/validation-014.md), [0.13](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-013.md)
or the [earlier search results by version](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmark.md).

The reports link to [older raw JSON and CSV files](https://github.com/angristan/tallyho/tree/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks).
From a full clone, extract a report or its data without changing branches:

```sh
git show 79c36b69fab23940203d404da1a4b03eee1b3f93:docs/benchmarks/parity-015.md
git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/parity-015.json > parity-015.json
```
