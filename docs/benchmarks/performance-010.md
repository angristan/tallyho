# Search latency and ranking checks in Tallyho 0.10

After one replacement on 100,000 tickets, a counted query combining
text, two tags and a time range took **190 µs** in 0.10, down from
**244 µs** in 0.9. The same query took 490 µs in native Tantivy.
The improvement held on clean tickets and after a deletion.

With ten million documents and 100 commits, 0.10 was **1.1% slower**
than 0.9 in the first run (21.21 vs 20.98 s) and **15.8% slower**
with the engine order reversed (24.90 vs 21.50 s). Native Tantivy took
50.44 and 48.83 s respectively. Compaction also took longer in 0.10.
The [score audit](#what-matched-tantivy) reproduced all 293,345,947
Tallyho score and document-ID pairs from 0.9.

The main tables use local revision `4cc5c0c`. A [second run](#checking-the-final-build)
checks the final build after a rounding fix in hybrid ranking.

## A filter on 100,000 tickets

The [ticket workload](../../tests/multifield.py) searches for
`title:deploy OR body:timeout`. The combined query adds `repo=db`,
`owner=a` and `stamp` from 50,000 to 99,999 inclusive. Each change
starts on a fresh copy. The edit replaces an unrelated token in
`d00050001`; the deletion removes that same ticket. It fails both
tag filters, so the combined result still contains 2,620 rows.

Each cell gives **clean / replacement / deletion** in microseconds,
with a count and a limit of 20. These are medians of six process
medians, one for each order of the three engines. Each process made
101 warm calls per query and collector.

| Query | 0.9 | 0.10 | Tantivy 0.26.2 |
| --- | ---: | ---: | ---: |
| Title: deploy | 57.4 / 54.1 / 52.9 | 47.4 / 53.3 / 50.2 | 57.5 / 64.3 / 65.0 |
| Body: timeout | 44.7 / 47.0 / 46.0 | 38.8 / 41.9 / 40.9 | 49.2 / 52.1 / 53.0 |
| Phrase | 722.9 / 775.4 / 769.4 | 720.7 / 771.7 / 769.5 | 1369.3 / 1414.0 / 1411.9 |
| Cross-field OR | 224.7 / 224.6 / 224.9 | 193.1 / 194.9 / 190.9 | 178.3 / 199.1 / 188.5 |
| Two tags | 26.5 / 27.8 / 27.7 | 26.5 / 27.9 / 27.7 | 363.0 / 357.9 / 358.0 |
| Time range | 13.0 / 14.2 / 14.2 | 13.1 / 14.4 / 14.1 | 356.4 / 349.6 / 358.9 |
| Combined | 242.1 / 244.3 / 244.6 | 190.8 / 190.1 / 188.6 | 480.7 / 489.8 / 484.0 |

The [ordered table scorer](../../tallyho/ordered_table.blood) now
decides before reading the postings whether to rank one list directly,
check visibility per hit, or accumulate a union. It reuses the score
buffer and checks dense tag columns in SIMD groups when a 64-row
page has at least eight candidates. Sparse pages keep individual
lookups. This targets the large, regular ticket segments.

- The counted combined query improved by 21–23% across the three
  snapshots. On the edited index, all six 0.10 medians fell between
  188 and 196 µs. The fastest 0.9 median was 243 µs. Without a count,
  the edited query took 192 µs versus 244 µs.
- On a clean cross-field OR, Tantivy was still faster with a count.
  Tallyho was faster without one (186 versus 292 µs). The tag-only and
  time-only queries changed by less than a microsecond in these runs.
- The [0.9 study](performance-09.md#one-change) found a clean-index
  regression against 0.8. The 0.10 combined median was also below the
  earlier 0.8 measurement of 210 µs. That comparison spans separate runs.
- With just the scorer change (`dae1bb3`), the deletion title query
  slowed by 1.6% counted and 2.7% top-only. The combined build did not
  repeat that slowdown. All 205,000 matches on the two terms, OR and
  combined query agreed with 0.9 in the separate full-page check.

## Larger indexes after one change

The ordered corpus has one text field. We repeated the fixed-snapshot
comparison in forward and reverse engine order, with 11 warm calls at
2M and five at 10M. These are counted **clean / replacement / deletion**
medians in milliseconds. There are only two process observations per cell.

| Query | 0.9 | 0.10 | Tantivy |
| --- | ---: | ---: | ---: |
| 2M, `quasar` | 0.087 / 0.076 / 0.078 | 0.097 / 0.079 / 0.086 | 0.073 / 0.081 / 0.077 |
| 2M, `w0` | 0.160 / 0.870 / 1.190 | 0.157 / 1.004 / 1.538 | 4.954 / 5.408 / 5.485 |
| 2M, Rare OR | 0.518 / 0.500 / 0.535 | 0.510 / 0.508 / 0.546 | 0.362 / 0.387 / 0.371 |
| 2M, Four-term OR | 12.902 / 12.753 / 13.047 | 12.885 / 13.127 / 13.025 | 21.563 / 22.748 / 21.810 |
| 10M, `quasar` | 0.998 / 0.954 / 1.098 | 0.843 / 1.103 / 0.914 | 0.898 / 0.571 / 0.749 |
| 10M, `w0` | 0.998 / 7.056 / 7.466 | 0.942 / 7.097 / 7.226 | 24.891 / 27.018 / 27.303 |
| 10M, Rare OR | 3.324 / 3.348 / 3.281 | 3.191 / 3.346 / 3.334 | 2.440 / 2.572 / 2.470 |
| 10M, Four-term OR | 62.729 / 62.771 / 62.571 | 63.596 / 64.405 / 62.819 | 107.264 / 113.023 / 112.159 |

The single-term observations varied. In a separate check, ten pairs of
Tallyho processes alternated which version ran first. Each repeated
`quasar` and `w0` 31 times. At 2M, counted `w0` after a deletion went
from 0.715 to 0.747 ms in that check, a smaller difference than in
the table. At 10M, clean `quasar` took 0.675 ms versus 0.506 ms for
0.9, reversing the initial comparison. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-010.json)
include both series. These measurements do not establish a general
speedup for single terms.

## Search after every commit

Each commit replaced eight rows and deleted two. All 1,000 affected
IDs were distinct. After each of the 100 commits one reader reloaded,
then ran each query with a count and again without. The second call
can benefit from the first. The four-term OR is `w0 OR w1 OR w2 OR w3`.

Each cell shows **p50 / p95 / p99 in milliseconds**, excluding the
initial open. We take observations 50, 95 and 99 in ascending order.

| Query | Count | 0.9 | 0.10 | Tantivy |
| --- | --- | ---: | ---: | ---: |
| 100K tickets, Combined | Yes | 0.603 / 0.706 / 0.718 | 0.599 / 0.676 / 0.698 | 0.947 / 1.289 / 1.369 |
| 100K tickets, Combined | No | 0.542 / 0.635 / 0.644 | 0.532 / 0.617 / 0.636 | 0.855 / 1.178 / 1.212 |
| 2M, Four-term OR | Yes | 15.32 / 16.40 / 16.77 | 15.13 / 16.40 / 16.80 | 23.28 / 25.13 / 25.20 |
| 2M, Four-term OR | No | 15.32 / 16.68 / 17.21 | 15.09 / 16.27 / 16.49 | 55.78 / 56.71 / 57.42 |
| 10M, `quasar` | Yes | 3.51 / 3.79 / 4.07 | 3.50 / 3.77 / 4.03 | 1.63 / 1.87 / 1.95 |
| 10M, `quasar` | No | 3.09 / 3.35 / 3.72 | 3.04 / 3.42 / 3.89 | 1.09 / 1.27 / 1.35 |
| 10M, `w0` | Yes | 10.79 / 11.60 / 12.45 | 10.78 / 11.91 / 12.60 | 29.90 / 31.39 / 31.86 |
| 10M, `w0` | No | 10.84 / 11.53 / 11.80 | 10.84 / 11.94 / 12.35 | 1.04 / 1.18 / 1.23 |
| 10M, Rare OR | Yes | 5.92 / 6.23 / 6.44 | 5.88 / 6.21 / 6.34 | 2.96 / 3.25 / 3.35 |
| 10M, Rare OR | No | 5.79 / 6.10 / 6.47 | 5.72 / 6.13 / 6.51 | 3.87 / 4.16 / 4.19 |
| 10M, Four-term OR | Yes | 71.20 / 75.03 / 75.69 | 71.18 / 75.95 / 76.43 | 112.43 / 121.80 / 126.64 |
| 10M, Four-term OR | No | 70.97 / 74.72 / 75.44 | 70.57 / 76.01 / 76.29 | 270.82 / 274.27 / 277.49 |

The smaller gain on mixed tickets matters. As segments accumulated,
the combined query's counted median was 599 µs versus 603 µs in 0.9.
The scorer helps the large regular segments. Each query also pays
for planning, filtering and collecting across the extra segments.

At 10M, Tallyho was faster on the counted common term and both versions
of the four-term OR. Tantivy was faster on the rare probes and on `w0`
without a count. Tallyho's counted dense OR rose from a median of 66.6 ms
over the first ten commits to 71.5 ms over the last ten.

[Tallyho](../../tests/updates.blood) includes planning, search and
returning IDs in its timer. It uses `tantivy_norms` and live statistics.
[Native Tantivy](../../tests/native-tantivy/src/updates.rs) builds its
query and collector before the timer, uses its own statistics and fetches
stored IDs afterward. Neither timer includes reading full documents
for display.

## Durable writes, reloads and compaction

Both engines write to a private index. Tantivy uses one writer thread,
a 128 MB budget, manual reader reloads and no automatic merges during
updates. Mixed wall time and peak resident memory cover the complete
process, including preflight checks, initial reads, writes, reader
reloads, all queries and result buffering. Commit and reload columns
give p50 / p95 / p99 in milliseconds.

| Index | Engine | Commit, ms | Reload, ms | Wall, s | Peak RSS, KiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K tickets | 0.9 | 5.43 / 5.86 / 5.92 | 0.31 / 0.42 / 0.43 | 1.209 | 24,332 |
| 100K tickets | 0.10 | 5.61 / 6.00 / 6.72 | 0.31 / 0.39 / 0.41 | 1.234 | 29,656 |
| 100K tickets | Tantivy | 39.50 / 44.67 / 49.44 | 0.99 / 1.68 / 1.72 | 5.058 | 61,864 |
| 2M | 0.9 | 6.12 / 11.87 / 17.41 | 0.51 / 0.68 / 0.77 | 4.694 | 41,760 |
| 2M | 0.10 | 6.00 / 9.63 / 15.31 | 0.50 / 0.64 / 0.65 | 4.598 | 41,708 |
| 2M | Tantivy | 48.62 / 68.50 / 91.46 | 1.09 / 1.65 / 1.75 | 14.474 | 71,336 |
| 10M | 0.9 | 8.33 / 42.29 / 69.35 | 0.96 / 1.05 / 1.06 | 20.976 | 182,380 |
| 10M | 0.10 | 28.81 / 49.96 / 111.72 | 0.92 / 1.02 / 1.03 | 21.211 | 182,116 |
| 10M | Tantivy | 37.57 / 207.34 / 256.30 | 1.14 / 1.79 / 1.92 | 50.439 | 131,096 |

The 10M commit difference was sensitive to the run. In reverse order
Tantivy took 48.83 s, 0.10 took 24.90 s and 0.9 took 21.50 s. Tallyho's
median commit was 33.90 ms on 0.10 and 28.57 ms on 0.9. A single
0.10 commit took 2.80 s. Across all commits the two versions spent
6.43 and 2.99 s writing, and 18.21 and 18.24 s in the search timers.
In the original order, 0.9 also had a long pause: 1.12 s on commit 48.
See the [separate traces](#why-commits-sometimes-take-longer) for how
much latency can change with one executable. We did not trace the
2.80 s pause, so its cause remains unknown.

We then compacted a copy of each updated index **once**. The first
time column measures the compaction call; the memory column covers the
whole process. Tallyho kept several segments. Tantivy merged to one.

| Index | Engine | Segments: clean → updated → compacted | Compact, s | Reload, ms | Peak RSS, KiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K tickets | 0.9 | 10 → 110 → 4 | 1.450 | 7.432 | 80,236 |
| 100K tickets | 0.10 | 10 → 110 → 4 | 1.449 | 7.367 | 80,372 |
| 100K tickets | Tantivy | 3 → 103 → 1 | 0.471 | 9.306 | 45,636 |
| 2M | 0.9 | 40 → 140 → 23 | 13.170 | 36.916 | 206,716 |
| 2M | 0.10 | 40 → 140 → 23 | 14.767 | 38.714 | 202,016 |
| 2M | Tantivy | 5 → 105 → 1 | 6.290 | 21.931 | 291,172 |
| 10M | 0.9 | 200 → 300 → 115 | 72.000 | 150.468 | 770,100 |
| 10M | 0.10 | 200 → 300 → 115 | 77.306 | 155.800 | 759,140 |
| 10M | Tantivy | 4 → 104 → 1 | 31.378 | 149.788 | 1,406,084 |

On the two larger indexes, 0.10 took 12% and 7% longer to compact
than 0.9. Neither the compactor nor the publication code changed.
One observation per engine cannot separate a code effect from machine
load and storage variation. At 10M Tantivy was faster to compact and
used more peak memory during that operation.

## What matched Tantivy?

Across the three mixed runs and their compactions, including opens
and excluding the reverse repeat, all **1,545** totals per engine
matched the expected counts. The two Tallyho versions returned the
same ordered IDs and scores with both collectors.

Tantivy's counted collector chose the same set of IDs as Tallyho on
633 pages and the same order on 211. Its counted and top-only collectors
disagreed on membership 11 times, all on the 10M dense OR. Each time
only the last slot's membership differed. The two cutoffs were equal
three times and one binary32 step apart eight times. The data preserve
the IDs, steps and cutoffs for each occurrence.

The [separate score check](../../tests/native-tantivy/README.md#check-every-matching-score)
walked all matches for seven ticket and eight ordered queries. It
included phrases, fuzzy prefix and a miss. For each corpus we checked
the clean snapshot, then live and physical statistics after replacement,
deletion, 100 commits and compaction. Physical statistics include
superseded rows in segments with survivors.

- All 27 Tallyho streams matched the [0.9 hashes](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-09.json)
  byte for byte. Compaction preserved the live score stream.
- Membership agreed with Tantivy. With both engines breaking ties by
  ascending ID, **all 207 top-20 lists** agreed, including empty lists.
  This check uses complete scores and a common tie rule. A normal
  collector can pick other documents at a tied cutoff.
- Scores and deeper orders differed. Each reversal below is a pair of
  documents ranked in opposite orders, excluding ties in either engine.
  Matches sum over the nine audits per corpus, so IDs can recur.

| Index | Matches | Reversals, mixed live | Mixed physical | Compacted live |
| --- | ---: | ---: | ---: | ---: |
| 100K tickets | 1,301,009 | 86 | 0 | 500,656 |
| 2M | 48,664,596 | 7,448,409 | 4,607 | 21,388 |
| 10M | 243,380,342 | 41,633,729 | 453,438 | 73,757 |

On tickets, compaction raised the largest absolute score difference to
0.01633. The [0.9 analysis](performance-09.md#why-a-native-merge-changes-ticket-rankings)
traces that effect to the body token count used by the native merge.

## Why commits sometimes take longer

The [0.9 study](performance-09.md#how-much-did-write-latency-vary)
reported a 29.20 ms median commit at ten million documents using
`26232d7`. The new traces all used one later 0.9 binary (`b7e2892`),
which includes changes to read-ahead. We reproduced that latency range
and found that most of the time went into filesystem synchronization.
No durability setting changed in 0.10.

Each run below started from a private copy of the clean 10M index.
We traced 100 commits, each replacing eight documents and removing two.
The four-query runs include both collectors for `quasar`, `w0`, the rare
OR and the dense OR between writes. The one-query run keeps only `quasar`.

| Traced 0.9 run | Commit p50 | Commit p95 | Four syncs p50 | Share of total commit time | Commit/sync correlation |
| --- | ---: | ---: | ---: | ---: | ---: |
| Four queries | 28.032 ms | 45.572 ms | 27.236 ms | 96.4% | .9989 |
| Same replay again | 9.904 ms | 19.460 ms | 8.880 ms | 89.4% | .9954 |
| One query | 6.309 ms | 6.738 ms | 5.706 ms | 90.7% | .9842 |

For each commit we summed the elapsed time in its four `fsync` calls.
The last column is Pearson's correlation with the commit duration in
the same row. The median time **outside** those calls was 0.786 ms
in the first run and 1.049 ms in the repeat. The two full replays
returned identical pages. The [writer](../../tallyho/storage.blood)
publishes the new segment and then `CURRENT`. For each file it syncs
the temporary file, renames it and syncs the parent directory. The
read-ahead changes between 0.8 and 0.9 left that sequence intact.

As a diagnostic on disposable data, we simulated success for the sync
calls. The median fell to 0.601 ms. That run provides **no durability
guarantee**. It is excluded from all engine comparisons. The normal
writer retains all four barriers.

A separate control wrote two small files per round (6,000 and 1,300 bytes)
and the same sequence of writes, syncs and renames. In 20 randomized
rounds, the median total per pair was 11.83 ms after 7 ms of CPU work,
15.09 ms after 180 ms of CPU work and 17.46 ms after a 180 ms idle
interval. A longer 1,550 ms CPU interval in ten rounds gave 10.81 ms.
Spacing and other activity can change the observed latency; the effect
was not monotonic. Device counters include other processes. The traces
do not isolate a specific kernel or device cause, and there are no
syscall traces from the original 0.8 and 0.9 measurements.

## Checking the final build

After the measurements, `77fd193` fixed a rounding error in relative
fusion for tiny positive scores. Both Linux CLIs reproduced the original
failure and passed the [regression case](../../tallyho/relative_tests.blood)
after the fix. The static change generator, update driver and score
auditor were byte-for-byte identical before and after the fix. Their
measurements above apply to both builds.

The general benchmark executable changed. We repeated the fixed queries
in all six orders of **0.9 / original 0.10 / corrected 0.10**. These
are separate measurements on the same nine snapshots. Each cell gives
the counted median across six process medians, with the same warm
repetitions as before.

| Index and query | Clean | Replacement | Deletion |
| --- | ---: | ---: | ---: |
| 100K combined, µs | 244.1 / 194.2 / 188.7 | 248.0 / 195.1 / 194.9 | 244.2 / 191.5 / 187.9 |
| 2M four-term OR, ms | 12.901 / 12.997 / 12.955 | 12.886 / 12.944 / 12.951 | 13.039 / 13.040 / 13.093 |
| 10M four-term OR, ms | 66.718 / 68.208 / 67.595 | 65.744 / 65.027 / 65.263 | 66.469 / 66.653 / 66.573 |

Across 162 processes, every total, ordered ID and returned score matched
the original Tallyho pages for both collectors. The combined ticket
query retained a 21–23% gain against 0.9. The 10M four-term OR changed
by −0.7% to +1.3%. The shared cgroup recorded 41 pages swapped in and
419 out over this repeat; the largest full memory stall fraction was
7.74%. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-010.json) keep these runs in `final_check`.

## Compatibility and recovery

For both [Linux builds](../compatibility.md#build-targets), the tests
ran on the x86-64 build host. From 0.9 to `77fd193`, the static CLI grew
from 5,660,752 to 5,697,616 bytes on x86-64 and from 4,674,304 to
4,705,216 on ARM64. Both have zero Nix store references. The release
build uses Blood 0.0.23 from
[grisetio/blood-nix v0.4.1](https://github.com/grisetio/blood-nix/tree/2fc168fc7611d011ecacc20c7e6a6d3ed063c89d)
and the generic CPU baseline.

- `blood check` and `blood lint` passed. The project had 22 lint
  advisories (74 in the workspace including dependencies). The full
  workspace passed 2,237 tests from a fresh cache; the optimized engine
  and benchmark run passed 1,528. The Linux integration checks also passed.
- The [migration checks](../compatibility.md#reproduce-the-migration-checks)
  and [interoperability suite](../../tests/cross_platform.py) passed.
  Native x86-64 and ARM64 under QEMU Cortex-A53 exchanged indexes in
  both directions, including old and new passage catalogs. We also
  checked 45 native JSON phrase cases with two predicates and 243
  matching scores and frequencies.
- [Stress tests](../stress.md) completed 500 rounds: 12,000 batches
  from three writers, 8,000 concurrent reads and 501 compactions.
  All 1,060 live rows matched at generation 12,502. Process kills during
  publication and compaction, and deliberate corruption of five kinds
  of data, exercised recovery with a running kernel.
- A separate, unchanged Blood consumer built on both Linux targets and
  passed its integration suite and 69 optimized tests. Across rebuilds,
  edits and deletions its two binaries returned 48 identical result
  pages from synthetic sessions. We also swapped writers between 0.9 and
  0.10 across architectures, in both directions. All four builds agreed
  on the sessions and metadata for 144 pages (12 queries, three snapshots,
  four writer sequences). Cached searches left every segment and `CURRENT`
  unchanged. These checks used no personal history. ARM64 emulation gives
  no hardware performance measurement.

We also checked the [Nix target helper](../../nix/target.nix) for all
18 combinations of supported host, target and optimization level.
On the Linux host, Blood emitted 202 LLVM modules per Mac target for
`th.main`. We verified their manifest digests, compiled them with
Clang 21.1.8 and linked diagnostic Mach-O libraries with LLD, using
full LTO for x86-64. Both libraries reported the intended architecture
and minimum macOS 15.0. The links allowed unresolved system symbols.
Linking an executable against the Apple SDK and running it on macOS
remain unverified.

## Reproduce

1. Use [the native comparison guide](../../tests/native-tantivy/README.md#check-every-matching-score)
   with `replay=1`. Run `fixture=multi size=100000`, then `fixture=ordered`
   at sizes `2000000` and `10000000`. The data call these `multi`,
   `ordered` and `large`. Use `b7e2892` for 0.9 and `4cc5c0c` for
   the timed 0.10 source. Select a different engine with the guide's
   `checkout` variable. The comparator used Tantivy 0.26.2, Rust 1.97.1
   and the locked Cargo release build. Tallyho used [static musl](../../bench.nix),
   generic CPU, release optimization 3 and LTO off.
2. Use the [single-change instructions](performance-09.md#repeat-a-single-change)
   with separate fresh copies. Check the stream, mixed and compact
   request hashes against [the data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-010.json). Pre-read
   every index file before each timed process. Use the listed process
   orders and repetitions for `--json` and native `read` or `multi-read`.
   Time the first four ordered probes and all seven ticket probes.
   The score audits use all eight ordered queries.
3. For the sync study, run the 0.9 `updates-static` on a disposable
   copy under `strace -f --seccomp-bpf -T -ttt` with
   `-e trace=fsync,fdatasync,rename,renameat,renameat2`, keeping the trace
   separate from JSON output. Pair consecutive groups of four successful calls
   with the 100 `commit` rows. For `quasar` alone follow the
   [one-query control](performance-09.md#reproduce). Tracing adds
   overhead. The simulated-success diagnostic is excluded.
4. This shared machine ran Linux 7.3.8 on an Intel Core Ultra 7 356H
   with Btrfs. The compared processes ran serially on CPU 5 with a
   6,471,680 KiB address-space cap. Other work could run concurrently.
   During the main 111 processes the shared cgroup recorded 53 pages
   swapped in and one out. Its largest full memory stall fraction was
   3.25% of a process interval, rising to 16.84% in the separate 120
   single-term processes. Those counters include other jobs.
