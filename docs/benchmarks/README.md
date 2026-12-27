# Tallyho benchmark results

These are measurements of particular revisions, machines and workloads.
Each report gives the inputs, settings and limitations. The default build
does not run benchmarks or fetch datasets.

## 0.16

| Question | Report |
| --- | --- |
| How long does it take to open an edited index and return a page? | [Opening and search latency](parity-016.md#first-search-on-a-new-reader) |
| Where do scores and ranks differ from Tantivy? | [Complete rankings](parity-016.md#complete-rankings) |
| How fresh are results during a durable write? | [Concurrent readers and writers](foreground-016.md) |
| Which exchange answers a question? | [Fictional conversations and notes](retrieval-016.md) |
| How does lexical ranking change across public collections? | [Seven collections](public-016.md) |
| What did the platform and recovery tests cover? | [Validation](validation-016.md) |

The [study plan](retrieval-016-plan.md), [candidate](retrieval-016-candidate.md)
and [frozen measurements](retrieval-016.json) are separate from the
[corrected replay](replay-016.json). `Auto` remains the default for evidence
selection. `Support` improved some citations and lost precision on short
notes.

## Reproduce a workload

Choose a [persistent search](../benchmark.md), [ANN](../ann-benchmark.md),
[passage](../passage-benchmark.md) or [recall](../recall-benchmark.md) driver.
For a Rust comparison, see [native Tantivy](../../tests/native-tantivy/README.md).
The synthetic fast-resume consumer checks in historical reports used an
unpublished application branch. They are separate from the engine workloads.

## Historical measurements

Older reports link to their raw JSON and CSV files in the
[archive at 507d6ca](https://github.com/angristan/tallyho/tree/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks).
The data remain in Git history. From a full clone, extract a single file
without switching revisions:

```sh
git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/parity-015.json > parity-015.json
```

To read an earlier study, start with [0.15](validation-015.md),
[0.14](validation-014.md), [0.13](performance-013.md) or the
[chronological list of earlier workloads](../benchmark.md).
