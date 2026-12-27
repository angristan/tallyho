# Tallyho and native Tantivy on up to two million documents

On 100,000 short documents Tallyho **opened in 0.842 ms** and occupied
**12,428,310 bytes**. A warm `database migration` phrase search took
**211 µs**, versus **559 µs** in native Tantivy. Tantivy was faster for
single terms, exact-count disjunctions and opening a reader.

At two million documents, committing the same 40 batches took **5.46 s**
in Tallyho and **8.19 s** in Tantivy. Reusing the reader matters:
Tallyho took 13.15 ms to open, versus 0.39 ms in Tantivy. Both built
smaller indexes than the JSON input. These synthetic runs used one
stored text field, ordered fixed-width IDs and the same token boundaries.
The [compact directory](../flat.md) applies to both short workloads.
The long workload and multi-field session indexes use the general layout.

## Native results

Results are medians of five independent trials at 100k short and 2k long,
and three at 2M short. Every trial starts with fresh index directories.
The [main runs](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ordered/native.json) commit once. The [large runs](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ordered/scale.json)
commit every 50,000 documents and also include a separate streaming 2k
control. The 2k columns below use only the five main runs. The 256-row
membership controls are excluded from all timings.

| Metric | 100k Tallyho | 100k Tantivy | 2k Tallyho | 2k Tantivy | 2M Tallyho | 2M Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Writer wall time (ms) | 349.79 | 318.90 | 225.05 | 157.14 | 5,461.38 | 8,188.76 |
| Open (ms) | 0.842 | 0.192 | 0.993 | 0.184 | 13.152 | 0.387 |
| Open + first rare term (ms) | 0.884 | 0.250 | 1.019 | 0.218 | 13.626 | 0.733 |
| Logical bytes | 12,428,310 | 13,600,863 | 8,357,456 | 9,745,248 | 249,808,308 | 265,159,702 |
| Segments | 2 | 1 | 1 | 1 | 40 | 5 |
| Writer peak RSS (KiB) | 143,352 | 68,812 | 60,360 | 41,788 | 76,808 | 117,924 |
| Reader peak RSS (KiB) | 11,532 | 14,736 | 11,536 | 14,012 | 90,212 | 33,836 |

The three inputs contained 2,464,585, 2,068,529 and 49,230,888 tokens
respectively. Writer time includes process startup, decoding, building,
commits and shutdown. Tantivy waits for background merges; Tallyho
leaves the 40 segments for explicit maintenance. Opening follows the
writer in a new process with a warm filesystem cache. Open + first
search sums the two intervals in each trial before taking the median.
The first search uses an exact count.

### Warm queries

Each cell gives the median of the per-trial **p50s in microseconds**.
Each query returns up to 20 results. The first call is separate, then
51 repeats at 100k and 2k, or 11 at 2M. The raw JSON also has first-call,
p95 and p99 timings. With 11 samples, p95 and p99 both select the slowest.

| Exact count + hits | 100k Tallyho | 100k Tantivy | 2k Tallyho | 2k Tantivy | 2M Tallyho | 2M Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rare term | 5.85 | 4.00 | 1.83 | 0.99 | 76.78 | 56.10 |
| Common term | 271.31 | 192.94 | 26.87 | 6.03 | 5,572 | 3,751 |
| Rare OR | 16.70 | 13.10 | 3.89 | 3.55 | 330.82 | 259.04 |
| Common OR | 975.66 | 697.45 | 82.43 | 21.66 | 20,419 | 13,905 |
| Fuzzy prefix | 90.56 | 121.89 | 6.45 | 6.52 | 1,839 | 2,383 |
| `database migration` | 211.44 | 558.78 | 11.81 | 13.04 | 4,329 | 11,146 |
| `w0 w1` | 3,009 | 6,570 | 1,769 | 1,945 | 60,241 | 130,631 |
| Miss | 0.673 | 0.327 | 0.568 | 0.293 | 3.56 | 0.95 |

| Hits without a count | 100k Tallyho | 100k Tantivy | 2k Tallyho | 2k Tantivy | 2M Tallyho | 2M Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rare term | 5.72 | 3.70 | 1.81 | 1.01 | 75.19 | 47.66 |
| Common term | 272.75 | 29.06 | 26.73 | 5.67 | 5,482 | 252 |
| Rare OR | 16.08 | 31.68 | 3.81 | 3.40 | 334.96 | 477.20 |
| Common OR | 974.66 | 1,842 | 82.27 | 48.45 | 20,418 | 36,921 |
| Fuzzy prefix | 90.83 | 103.35 | 6.45 | 6.22 | 1,817 | 2,011 |
| `database migration` | 211.46 | 554.81 | 11.82 | 12.98 | 4,303 | 11,026 |
| `w0 w1` | 3,011 | 6,548 | 1,763 | 1,922 | 60,359 | 132,006 |
| Miss | 0.665 | 0.302 | 0.569 | 0.267 | 3.66 | 0.68 |

The rare term is `quasar`, the common term `w0`. Rare OR adds `nebula`
and `pulsar`; common OR uses `w0` through `w3`. `migart` matches two
dictionary entries with one prefix edit. Both phrases require adjacency.
The [driver](../../tests/tantivy.py) measures planning and stable ID
materialization in Tallyho. Tantivy query construction and lookup of
stored IDs from result addresses happen outside `Searcher::search`.

Omitting the count made Tantivy's common-term query much faster. The
same change made its common OR slower on these short corpora. Tallyho's
two collectors took similar time on those queries. The largest measured
search gap in Tantivy's favor was the 2M common term without a count.

### Result checks

For each profile the driver checks every hit on 256 documents, then
checks totals, unique IDs, eligibility and score order on the larger
corpus. The two Tallyho collectors agreed on IDs, order and scores.
At 100k and 2k, the exact pages shared all 20 IDs on all 14 nonempty
queries in each trial. The 737 and 1,048 strictly ordered pairs per
trial had zero reversals. The largest absolute score difference was
below 0.00000165. Ties are excluded from the strict pair count.

At 2M, **16 of 21 nonempty exact pages had different ID sets**. For
each disagreement the driver rescored the union of the two pages in
both engines, outside the timer. All 386 differing entries across these
pages tied exactly with the last result in each engine. Across the
three trials there were 1,851 strict shared pairs and zero reversals.
The maximum absolute score difference including rescored IDs was
below 0.00000090. Counts below include repeated queries across trials.

| Query | Matches at 2M | Shared IDs out of 20, by trial |
| --- | ---: | --- |
| Rare term | 20,619 | 0, 0, 0 |
| Common term | 1,936,873 | 20, 20, 19 |
| Rare OR | 52,458 | 18, 18, 17 |
| Common OR | 1,997,010 | 20, 20, 20 |
| Fuzzy prefix | 753,247 | 0, 0, 0 |
| `database migration` | 181,819 | 0, 0, 0 |
| `w0 w1` | 465,160 | 19, 19, 17 |

A tied cutoff can produce completely disjoint pages. The audit cannot
detect an eligible, higher-scoring hit omitted by both implementations.
Do not assume identical pagination across engines.

### Memory and point reads

Each trial also ran five fresh processes per profile per engine.
These are the medians of 15 samples per profile at 2M. A query profile
opens the reader, runs each collector twice and checks the pages against
that engine's main run. All these samples reported zero major faults.

| 2M reader | Tallyho peak KiB | Tantivy peak KiB | Tallyho minor faults | Tantivy minor faults |
| --- | ---: | ---: | ---: | ---: |
| Open only | 57,688 | 11,540 | 4,155 | 278 |
| Rare term | 60,760 | 12,448 | 4,203 | 480 |
| Common OR | 89,076 | 17,692 | 4,645 | 566 |
| `w0 w1` phrase | 76,840 | 22,320 | 4,519 | 640 |

Opening alone accounts for much of the difference. Linux `wait4`
includes file-backed resident pages and a small process launcher, which
sets a floor near 11 MiB. Peak RSS is not a heap allocation measurement.
The [ordered reader](../flat.md) validates directory boundaries and the
term transducer and loads field lengths when opening.

For point reads, both engines warm up with the exact key sequence, then
time one pass including lookup, decoding, ID checks and CRC32. Tallyho
uses `get`; Tantivy searches for the raw ID and fetches the stored
document. Each engine produced the same byte count and checksum for
each sequence. Times are median microseconds per record.

| Documents | Reads per sequence | Tallyho sequential | Tantivy sequential | Tallyho random | Tantivy random |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100k short | 1,000 | 0.345 | 0.993 | 0.343 | 5.814 |
| 2k long | 1,000 | 5.542 | 2.989 | 5.534 | 6.841 |
| 2M short | 512 | 0.393 | 1.276 | 0.540 | 5.854 |

## Updates, sparse edits and compaction

The 2M Tallyho rewrite took a median **5.46 s** and peaked at 234,960 KiB.
It reduced the segment count from 40 to 23, lowered logical bytes from
249,808,308 to 241,684,741 and reopened in 10.40 ms. Verification ran
before and after each rewrite. Exact and top-k pages retained their IDs,
scores, order and totals where applicable. Compaction is measured
separately. Adding this rewrite to the writer time changes the comparison
with Tantivy's default merge policy.

A separate [interleaved experiment](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ordered/sparse.json) opened the same
files with two Tallyho readers, alternating which ran first. Each cell
is the median of 15 fresh processes. `bench-base` is `fbd7c52`, after
the compact layout landed; `bench-latest` is `7c3708f`, which keeps the
ordered base ranges and stores only newer live IDs in a map.

| Index | Segments | Before (ms) | Current (ms) | Before peak KiB | Current peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100k | 2 | 0.653 | 0.593 | 11,540 | 11,540 |
| 2M | 40 | 15.396 | 13.123 | 57,392 | 57,244 |
| 2M plus edits | 41 | 202.477 | 13.324 | 209,900 | 57,724 |
| Edited and compacted | 23 | 12.723 | 10.802 | 54,692 | 54,524 |

One batch replaced IDs 0–499 with `changed quasar`, added `d30210001`
with `added`, removed IDs 510–1009 and deleted the absent ID `never`.
The edited index kept 1,999,501 live documents. Reopening it caused
4,169 minor faults versus 44,132 before the change. The two readers
returned identical pages and scores for all eight queries in both
modes. Rewriting the edited copy once took 13.48 s wall time and 6.01 s
user CPU. That single run used a separate working directory and is not
part of the three-trial compaction comparison.

The [lifecycle workload](../lifecycle.md) uses variable-width IDs,
two fields and a different vocabulary. It replaces 1% of documents and
checks that the pinned reader sees the original contents until reload.
Medians of five [short](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ordered/lifecycle-short.json) and five
[long](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ordered/lifecycle-long.json) trials, with 101 warm searches per phase:

| Metric | 100k short | 2k long |
| --- | ---: | ---: |
| Append commits | 100 | 2 |
| Summed append time (ms) | 124.93 | 79.91 |
| Replacement time (ms) | 1.68 | 0.92 |
| Newly published bytes | 154,430 | 23,172 |
| Compaction (ms) | 187.64 | 85.03 |
| Reader reload (ms) | 15.94 | 0.36 |
| Segments before → after | 101 → 2 | 3 → 1 |
| Warm `migration` p50 (µs) | 376.33 → 187.84 | 9.50 → 5.86 |

## Change since the 0.1.0 candidate

These five-trial runs used the same driver with the Python binding.
They compare the [frozen candidate](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ordered/previous.json) and
[current engine](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ordered/binding.json) on the same host. The last column
comes from the current runs. Python binding overhead and different
toolchains make these Tantivy numbers distinct from the native results.

| 100k short | Candidate | Current | Tantivy via Python |
| --- | ---: | ---: | ---: |
| Writer (ms) | 314.59 | 351.71 | 483.50 |
| Open (ms) | 12.437 | 0.840 | 0.273 |
| Logical bytes | 20,738,020 | 12,428,310 | 13,614,036 |
| Rare term p50 (µs) | 10.70 | 5.79 | 7.65 |
| Rare OR p50 (µs) | 91.75 | 16.19 | 25.08 |
| `database migration` p50 (µs) | 1,050.61 | 211.58 | 551.48 |
| `w0 w1` p50 (µs) | 6,676.99 | 3,007.52 | 6,543.35 |

The current short index is 40.1% smaller. The writer took 11.8% longer.
At 2k long, both Tallyho versions used 8,357,456 bytes. The exact
`database migration` p50 fell from 25.54 to 11.79 µs there, while common
OR grew from 77.33 to 82.53 µs. The [original candidate report](0.1.0.md)
used separate trials.

## Reproduce

Measured 25 December 2026 on Linux x86-64, Intel Core Ultra 7 356H.
The isolated jobs had an 8 GiB cgroup memory limit. Measured commands
and children ran on logical CPU 1. The main comparison used a private
tmpfs. No OS cache flush was attempted. Host load, fixed engine order
(Tallyho first) and filesystem choice can affect the measurements.

Blood 0.0.19 (`f147a5ac`, store `c0ae8ad1`) used `--release --opt 3`.
Two clean builds produced identical executables. The Nix CLI also matched.
Tallyho source was `7c3708fd7293985f22ed51b531eb514c0435065a`; the
candidate was `7124eac16ca268ffd680fa86da44e7d3b03d2310`. The earlier
sparse reader was `fbd7c5281c32b34416ad86a86366da6fd4f33e7e`.
The [native comparator](../../tests/native-tantivy/README.md) used
Tantivy 0.26.2, rustc 1.97.1, Cargo release optimization level 3 and
bundled zstd 1.5.7. The separate CPython 3.14.10 binding used Tantivy
0.26.2 and system zstd 1.6.0. Both references used one indexing thread
and a 128,000,000-byte budget. Tallyho used `tantivy_norms`.

| Executable | SHA-256 |
| --- | --- |
| `th` | `72d47749b41b483c1560ea499fdc41e3b06cf71b5fc546eb9a4beb8c28b472f8` |
| `bench-th` | `85ee166bb265245c8bbeefb23545aad748832f74507f74924fedd20df28c3656` |
| Native Tantivy | `6e2725758f27c056c7f5cc32f86a6c9972c8edf5b267fab30406eef4a7f7c40e` |
| Candidate CLI | `4abb263b254ca5657a1b9835864aefb20df2414ca22465f1d97a7df77893b422` |
| Candidate benchmark | `30704642f94180c15e920fbe92f470c8efaa6fdc5821bea8ded8ac3643159561` |
| Earlier sparse reader | `0e2a976ba280bde1ce8afdd455ee02e91b7b53fc9d79ab22391cb113c3a9355c` |

Follow the [workspace setup](../benchmark.md). Build the frozen candidate
in its own clean workspace and copy its executables as `old-th` and
`old-bench`. Set `TANTIVY_PATH` as in the setup. The linked JSON files
contain the unrounded reports in trial order. Select a different CPU if
needed.

```sh
set -eu
export RAYON_NUM_THREADS=1
tv=./tests/native-tantivy/target/release/native-tantivy
run() { taskset -c 1 python3 -ISB tests/tantivy.py "$@" --tantivy-norms --limit 20 --long 2000; }
for i in 1 2 3 4 5; do
  run ./th ./bench-th --native "$tv" --short 100000 --repeats 51 \
    --reader-profiles 5 --compact --gets 1000 > "native-$i.json"
  run ./old-th ./old-bench --binding "$TANTIVY_PATH" \
    --short 100000 --repeats 51 > "previous-$i.json"
  run ./th ./bench-th --binding "$TANTIVY_PATH" \
    --short 100000 --repeats 51 > "binding-$i.json"
  taskset -c 1 ./bench-th --lifecycle short 100000 101 > "lifecycle-short-$i.json"
  taskset -c 1 ./bench-th --lifecycle long 2000 101 > "lifecycle-long-$i.json"
done
for i in 1 2 3; do
  run ./th ./bench-th --native "$tv" --short 2000000 --repeats 11 \
    --reader-profiles 5 --compact --gets 512 --batch-size 50000 > "scale-$i.json"
done
```

For the separate sparse experiment, generate the same corpora with
`corpus` in the driver (seed 173, length 24). Keep the index directories
after ingestion. Use `th commit` on a copy of the large index with the
edit batch above, then `th compact` on another copy. Pass
`{"queries":[],"repeats":1}` to each `bench-th --json INDEX` process to
isolate opening. Run both collectors again with the original eight queries,
a limit of 20, `tantivy_norms: true` and two warm repetitions to compare
the pages.
