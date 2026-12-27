# Tallyho 0.6: portable builds and search performance

After editing one of 80,000 passages, refreshing the open reader and
its HNSW graph took **0.96 ms**. Synchronizing the saved graph with
the same edit took **462 ms**, even with the index and graph already
loaded for that step. Keep the pair open when updates are frequent.

The [Linux CLI](../compatibility.md#build-targets) runs as a single
executable. The compiler runs on the build host only. All measurements
below used synthetic data on Linux x86-64. [Trial data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/portable.json)
include host glibc and static musl builds. Unless marked static,
timings below use the host build.

## Build targets

| Target | Release `3`, bytes | `s`, bytes | `z`, bytes |
| --- | ---: | ---: | ---: |
| x86-64 Linux | 5,425,104 | 4,525,904 | 3,590,672 |
| ARM64 Linux | 4,464,992 | — | — |

`3` prioritizes speed. `z` saved 34% on x86-64. Sizes count
the stripped `th` binary alone. Every tested Linux build used a generic
CPU target. ELF headers had no interpreter, shared libraries or runtime
search paths, and Nix reported no references from the outputs.

- **Linux:** built both targets on x86-64. Ran the default binaries with
  QEMU's `qemu64` and `cortex-a53` CPU models. The
  [cross-platform test](../../tests/cross_platform.py) exchanged indexes
  in both directions, including typed documents, compaction, embeddings,
  passage citations and graph caches. It also passed between 0.5 and 0.6
  on x86-64. These checks give no native ARM timings.
- **macOS:** the Linux diagnostic generated 194 arm64 Mach-O objects
  from Blood IR. On Intel, separate compilation hit a relocation error.
  Combining the modules worked, and full LTO produced a diagnostic
  library with a macOS 15.0 deployment target. That link allowed unresolved
  system symbols. Neither executable has been linked against Apple's SDK
  or run on macOS. See [build requirements](../compatibility.md#build-targets).

## Refreshing one exchange

[The fixture](../passage-benchmark.md#measure-grouped-search-at-scale)
has 16 passages per conversation and one 256-dimensional scaled I8
vector per passage. Each run changes one exchange in a single source,
encodes one new vector and reuses the other 15 in that source. Both
graph paths see that same commit and must reach the same generation.

| Operation, ms | 32k passages | 80k passages | 80k static |
| --- | ---: | ---: | ---: |
| Retained graph and reader, one edit | 0.671 | 0.956 | 0.846 |
| Retained graph and reader, unchanged | 0.043 | 0.072 | 0.038 |
| Synchronize the detached graph | 194.425 | 462.151 | 448.822 |
| Load the saved graph | 384.965 | 973.438 | 706.804 |
| Reopen the index after the edit | 37.517 | 90.930 | 150.817 |
| Save the synchronized graph | 64.684 | 164.497 | 141.819 |
| Reader alone after restoring the original | 1.041 | 2.471 | 1.874 |

`refresh_ann` [verifies the existing snapshot](../live-readers.md#refresh-a-disk-reader-between-requests)
and can process just the appended segments. It reused 31,999 or 79,999
vectors. This timing includes the reader reload. It excludes publishing
the edit and writing the updated graph. A graph loaded from disk must
validate every vector against the new snapshot. The table separates
that `sync_ann` work from file I/O. Both paths can use warm filesystem
caches. The retained path ran first.

The final row is a separate `AutoReader` measurement: after both graph
checks, the driver restores the original exchange and times the next
reader refresh. It cannot be subtracted from the graph timing. File
replacement, missing stamps and compaction can require a full reopen.
See [refresh and recovery](../ann.md#refresh-and-recovery) for the
ownership rules on failure.

At 80k the index used **73,327,512 bytes** and the saved graph added
**31,369,679 bytes** before the edit. Initial graph construction took
**42.31 s**. Checking an unchanged conversation took
**133.13 ms** with a fresh snapshot and **0.114 ms** with an open
reader. These figures include planning and confirming there was
nothing to publish. The retained measurement uses the median of 16
repetitions per trial.

## Retrieval quality and latency

We ran 100 queries per collection. Each returned ten distinct
conversations, their winning passages and up to one neighboring
passage on either side. Timings are in milliseconds. Overlap counts
a hit only when both the source and its winning passage appear in the
exact top ten. “Same first” counts queries with the same conversation
and passage in first place.

| Passages | Search | p50 | Overlap | Worst of 10 | Zero overlap | Same first |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 32k | Exact | 37.189 | 100% | 10 | 0 | 100/100 |
| 32k | `ef=100` | 1.294 | 93.2% | 0 | 4 | 92/100 |
| 32k | `ef=500` | 3.255 | 98.4% | 8 | 0 | 97/100 |
| 32k | `ef=1000` | 8.023 | 98.9% | 9 | 0 | 99/100 |
| 80k | Exact | 89.483 | 100% | 10 | 0 | 100/100 |
| 80k | `ef=100` | 1.756 | 88.9% | 0 | 5 | 91/100 |
| 80k | `ef=500` | 4.040 | 97.8% | 8 | 0 | 98/100 |
| 80k | `ef=1000` | 6.815 | 98.4% | 8 | 0 | 98/100 |

`ef=500` was a useful starting point on this clustered workload. At 80k
it matched the exact winner on 98 of 100 queries. The smaller `ef=100`
missed every exact neighbor on five queries. An exact fallback helps
when a filter leaves too few candidates. It cannot detect a full page
of poor candidates. The separate selective probe at `ef=10` triggered
the fallback and matched the exact page in every trial.

For the first 16 queries, asking for a second match with `ef=500` recovered
155 of 160 exact passage pairs at 32k and 156 at 80k. Every shared
primary had the correct runner-up. At 80k, the paired request took
4.14 ms at the median. These vectors are synthetic; for
answer quality with language embeddings, see the [judged study](passages.md).

## Recent results

On a 100,000-row in-memory index, each request ranks the first 50
IDs by a numeric field and returns the exact count. `group=b` selects
75,000 rows. The [driver](../../bench/recent.blood) checks the page
against exhaustive ranking and checks `count` and `top_k` separately.
The ordered, scattered and tied fields use the same IDs and tags.

| Order | Filter | Search p50, µs | Search p95, µs | Exhaustive p50, µs | Static search p50, µs |
| --- | --- | ---: | ---: | ---: | ---: |
| Ascending | None | 20.97 | 24.20 | 13,820.26 | 21.51 |
| Ascending | `b` | 198.81 | 207.36 | 12,555.85 | 214.27 |
| Scattered | None | 795.45 | 816.09 | 5,917.18 | 796.20 |
| Scattered | `b` | 796.12 | 804.90 | 6,114.20 | 828.05 |
| Tied | None | 1,478.75 | 1,549.02 | 5,218.37 | 1,606.59 |
| Tied | `b` | 1,833.95 | 2,007.85 | 5,964.70 | 1,884.17 |

The [scan](../packed.md#count-a-tag-or-show-recent-hits) compares the
minimum values of the first and last populated pages and starts at the
end with the higher one. On ascending data that puts the newest rows in
the heap immediately, so the scan can skip ranking most older pages.
In the scattered fixture every page needs six bytes per delta. Its
upper bound exceeds the largest time in the index, so the scan visits
every eligible row. When all times tie, the scan reads a constant value
per page and compares every eligible ID. The order of those IDs affects
how often the heap changes.

These times exclude opening the index and fetching stored documents.
Large offsets can require a larger heap and more work before any
page can be skipped.

## Nested search

The [mapped session workload](../nested-execution.md#reproduce-the-session-search-benchmark)
combines exact search, fuzzy prefixes, directory matching and recency.
Each request asks for 20 hits and an exact total across 100,000 rows.
The numbers include planning and scoring. They exclude parsing,
opening, preview retrieval and terminal output.

| Input | Hits | Search p50, ms | Search p95, ms | Exhaustive p50, ms | Static search p50, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| `migration` | 1,743 | 0.506 | 0.705 | 2.183 | 0.654 |
| `absent missing` | 0 | 0.004 | 0.005 | 0.859 | 0.006 |
| `release` | 99,998 | 25.464 | 26.891 | 24.522 | 28.860 |
| `releas` | 99,998 | 18.334 | 19.888 | 17.872 | 20.142 |
| `src` | 100,000 | 11.947 | 12.197 | 12.467 | 12.494 |
| `app` | 99,421 | 12.349 | 12.561 | 12.648 | 13.263 |
| `migration release` | 100,000 | 25.267 | 27.212 | 24.780 | 30.009 |
| `migrat releas` | 1,168 | 9.514 | 11.108 | 9.932 | 13.709 |

Skipping unmatched rows pays off most for a miss or a selective query.
Broad queries like `release` score nearly every row and take about as
long as the exhaustive scan. The two paths produced identical totals,
IDs and scores across the trials.

## Two million documents

The [lexical workload](../benchmark.md#replay-the-two-million-document-workload)
contains 49,230,888 tokens in 329,540,003 bytes of JSON. One writer
commits 40 batches of 50,000 documents. A fresh reader then opens the
40 segments. Each of four builds wrote **245,616,592 bytes** of index
files. Both versions use the same release compiler and CPU baseline.

| Source / libc | Write, s | Write range, s | Open, ms | Writer RSS, KiB | Reader RSS, KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.5 / glibc | 15.38 | 9.45–21.16 | 1.415 | 77,820 | 39,168 |
| 0.6 / glibc | 18.01 | 16.55–18.07 | 1.345 | 77,572 | 39,320 |
| 0.5 / musl | 18.04 | 17.65–28.39 | 1.498 | 63,024 | 37,096 |
| 0.6 / musl | 16.78 | 16.00–30.06 | 1.460 | 62,884 | 36,960 |

The writer time includes startup, input decoding, commits and shutdown.
Opening measures `open_index` inside the reader process. RSS is each
process's high-water mark, including the pages it touched. The timing
ranges show how much these trials varied on a shared machine.

The table below gives warm **top-20 latency in microseconds** without
a total. Exact searches ran first on the same reader. The fixture
[defines the eight queries](../../tests/tantivy.py) and independently
tracks membership. Both collectors returned identical IDs and scores
in order across all 12 runs. All exact totals matched the fixture.
`th verify` passed for each build's first index.

| Query | Matches | 0.5 glibc | 0.6 glibc | 0.5 musl | 0.6 musl |
| --- | ---: | ---: | ---: | ---: | ---: |
| `rare_term` | 20,619 | 166.61 | 168.67 | 178.03 | 180.49 |
| `dense_term` | 1,936,873 | 175.50 | 167.20 | 167.79 | 169.02 |
| `rare_or` | 52,458 | 636.26 | 635.94 | 676.72 | 679.10 |
| `dense_or` | 1,997,010 | 47,419.03 | 45,700.39 | 50,612.28 | 50,332.10 |
| `fuzzy_prefix` | 753,247 | 3,600.81 | 4,245.30 | 3,835.02 | 4,478.77 |
| `phrase` | 181,819 | 7,317.45 | 7,573.89 | 12,035.76 | 12,177.17 |
| `dense_phrase` | 465,160 | 87,485.34 | 87,767.18 | 96,693.51 | 95,684.02 |
| `miss` | 0 | 5.74 | 5.97 | 5.96 | 6.20 |

The broad fuzzy prefix took **18% longer with glibc** and **17% longer
with musl** in 0.6. In both builds, even the fastest 0.6 trial was
slower than the slowest 0.5 trial for this query. The trials compare
whole versions and do not isolate the cause. The write times varied
too much to establish a consistent indexing advantage. For a direct
comparison with native Tantivy on an earlier compiler, see the
[previous study](scale.md). The host conditions differ.

## Reproduce

The trials used an Intel Core Ultra 7 356H on a shared Linux host with Btrfs,
logical CPU 5, Blood 0.0.23, a generic CPU target, release optimization
`3` and LTO disabled. Variations in load, caches and CPU frequency affect
these results. Compare methods within each workload. The
[static build helper](../../nix/target.nix) also changes compiler and
linker settings, so differences between builds cannot be attributed
to libc alone.

```sh
out=$(nix-build --no-out-link bench.nix)
for trial in 1 2 3; do
  for mode in recent nested; do
    "$out/bin/bench-th" "--$mode" 100000 31 > "$mode-$trial.json"
  done
  for sources in 2000 5000; do
    "$out/bin/bench-th" --passage-scale "$sources" 100 > "passages-$sources-$trial.json"
  done
done
"$out/bin/bench-static" --recent 100000 31 > recent-static.json
"$out/bin/bench-static" --nested 100000 31 > nested-static.json
"$out/bin/bench-static" --passage-scale 5000 100 > static-5000.json
```

The page tables report medians of three trials' warm percentiles
(31 repetitions each). The first call of each method is excluded.
Passage retrieval uses the median of three per-trial query medians.
Maintenance times are medians of the single operations in those three
trials. The static page and passage columns each use one additional run.
The [trial data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/portable.json) give nanoseconds, counts, sizes and
executable SHA-256 digests. Under `rankings`, each row lists ten
`source:passage` identifiers for one query in rank order. The orders
were identical across trials for each size and search method, so the
file stores them once. For the first 16 queries, `paired_exact` and
`paired_ef500` give the second passage ordinal in each result's own
primary order. Each trial also records the two filtered pages under
`ordinal_zero_exact` and `ordinal_zero_ef10`.

The two-million-document comparison used the [standalone replay](../benchmark.md#replay-the-two-million-document-workload)
with Tantivy-compatible norms, 11 warm repetitions and three interleaved
trials per version and build. It reports medians across the trials, using
each trial’s warm p50 for search. The JSON also includes exact search
latency (`search_ns`) and top-k latency (`top_ns`) for each trial.

The local Tallyho revisions used for the measurements were
`04d66598dba0ddb1d39026802b3e53433cf34b7c` (0.6) and
`a4e9e8620ce0db9f4157d4d6237140751c4fa017` (0.5).
Use [bench.nix](../../bench.nix) from 0.6 for both. Supply a clean
0.5 checkout with `--arg src /absolute/path/to/checkout` to build the
older benchmark with the same toolchain.
