# Search, updates and reopening in Tallyho 0.12

On ten million ordered documents, 100 small commits wrote **621,330
bytes**, down from **3,184,622** in 0.11. The number of sync calls
stayed at 208. The writer still wrote 1.86 times as much as 0.10.
With four queries after each commit, the [99th percentile of commit
time](#ten-pairs-of-mixed-runs-at-10m) rose from **52 to 249 ms** across
ten pairs. With a single cheap query it fell from 8.50 to 7.08 ms.

The filtered ticket search that regressed in 0.11 took **256 µs**
after one replacement, down from 286 µs in the same comparison.
Other queries got slower. With a million vectors, the public reader
opened faster in **17 of 20 pairs** both with and without a trusted
receipt. The [opening measurements](#opening-a-million-vector-index)
include all four 0.12 builds and a repeat on the final executable.

[Tantivy comparisons](#where-tantivy-rankings-differ) now separate
single-precision arithmetic from length bucketing and the choice of
live or physical statistics. The new mode brought many scores closer
to Tantivy's. It costs more to search, and different merge statistics,
logarithms and addition orders can still reverse ranks. Tallyho keeps
double precision by default.

All measured documents, mutations and vectors here are synthetic.
See the [retrieval study](retrieval-012.md) for answer accuracy and
public collections, and [reproduction steps](#reproduce) for the
builds, machine and inputs.

[Search and write data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-012.json) · [ANN data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ann-012.json) ·
[Ranking data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-012.json)

## Search on a fixed snapshot

The [0.11 study](performance-011.md#search-on-a-fixed-snapshot) found
a 5.5% slowdown on a filtered ticket search after replacing one row.
The query combines `title:deploy OR body:timeout` with `repo=db`,
`owner=a` and timestamps from 50,000 to 99,999. It still matches 2,620
rows after replacing `d00050001`.

When a required numeric range rules out an entire segment, 0.12
[checks its postings](../../tallyho/ordered_table.blood) without
building a union or calculating scores for those rows. The
[gap decoder](../../tallyho/ordered_blocks.blood) also checks the
width of packed deltas once per block. Segments that might contribute
still use the ordinary filters.

The counted medians were **300.5 / 286.4 / 255.6 µs** on 0.10,
0.11 and 0.12 respectively. We ran each of the six orders twice,
with 101 warm searches per collector and query. Version 0.12 beat
each older version in 9 of 12 trials. The 0.12 median was 10.8%
lower than 0.11 and 14.9% lower than 0.10.
The median of the 12 paired changes was −11.5% against 0.11 and
−19.7% against 0.10. After this one edit the 0.11 and 0.12 indexes
were byte-identical. The top-only medians were 295.0, 298.4 and
239.5 µs for 0.10, 0.11 and 0.12.

### Search and open costs

The tables focus on the filtered ticket query above and on
`w0 OR w1 OR w2 OR w3` for the larger collections.
After 100 commits, they matched 2,692 tickets, 1,996,811 of the 2M
documents and 9,984,861 of the 10M. “Counted” returns the exact
number of matches and the top 20. “Top” returns the top 20 alone.
Each cell reports the median of process medians, in **milliseconds**,
with 0.11 first. Each process opened the snapshot once. We pre-read
the files, ran both collectors on all seven ticket or four ordered
queries, and checked counts, IDs, score bits and order.

Here are four paired runs per snapshot with the final benchmark.
Each version went first twice. The single change used the same bytes,
and each engine used its own manifest after 100 commits.

| Snapshot | Open | Counted | Top |
| --- | ---: | ---: | ---: |
| 100K, clean | 23.959 → 19.435 | 0.270 → 0.235 | 0.287 → 0.234 |
| 100K, replace one | 28.943 → 12.846 | 0.283 → 0.232 | 0.277 → 0.243 |
| 100K, 100 commits | 27.686 → 75.704 | 1.572 → 1.756 | 1.770 → 0.981 |
| 2M, clean | 3.571 → 14.075 | 21.831 → 25.069 | 22.790 → 20.910 |
| 2M, 100 commits | 55.592 → 68.415 | 29.545 → 26.273 | 31.813 → 26.169 |
| 10M, clean | 51.913 → 80.197 | 155.303 → 137.982 | 166.220 → 128.798 |
| 10M, 100 commits | 154.014 → 134.742 | 164.761 → 263.858 | 174.787 → 157.517 |

Across all 74 query, collector and snapshot combinations in this
series, the median fell in 30 and rose in 44. The largest relative
increase was on a clean 2M counted search for `w0`: 0.211 → 1.009 ms.
On the updated 10M index the common OR was slower in three of four
pairs with counting, but faster in three of four without counting.
A separate six-pair series on `837bb6e` showed the same split in
medians: 90.14 → 118.84 ms counted and 126.98 → 93.34 ms top-only.

The machine was busy. The 56 processes above used 60.38 CPU seconds
in 116.98 seconds of elapsed process time. They incurred 2,438 major
page faults, including 1,341 in one 0.12 process on the updated 10M
index. That process took 12.16 seconds overall and spent 3.73 seconds
on CPU. Pre-reading the files did not keep every page resident.

### Repeat with the same executables

We repeated all four pairs in the same order on the same CPU,
using identical input bytes and pre-reading each index again. The
repeat used 36.44 CPU seconds in 37.18 elapsed seconds across 56
processes, with no major page faults. The host was still shared.
Values are in **milliseconds**, 0.11 → 0.12.

| Snapshot | Open | Counted | Top |
| --- | ---: | ---: | ---: |
| 100K, clean | 5.157 → 4.907 | 0.210 → 0.172 | 0.206 → 0.171 |
| 100K, replace one | 4.480 → 4.776 | 0.204 → 0.179 | 0.208 → 0.175 |
| 100K, 100 commits | 7.651 → 7.725 | 0.660 → 0.646 | 0.653 → 0.608 |
| 2M, clean | 2.263 → 2.071 | 13.870 → 13.557 | 14.312 → 13.222 |
| 2M, 100 commits | 9.332 → 9.067 | 17.549 → 16.746 | 17.000 → 16.699 |
| 10M, clean | 10.864 → 10.918 | 70.738 → 66.190 | 71.237 → 66.335 |
| 10M, 100 commits | 40.939 → 38.369 | 80.396 → 77.922 | 78.762 → 78.470 |

In this repeat, 42 of the 74 search medians fell and 32 rose.
The filtered query after one replacement improved in every pair,
both counted and top-only. The 10M common OR after 100 commits took
less time in three of four counted pairs. Its top-only median barely
changed. The earlier 60% counted slowdown on this snapshot did not
recur in the quieter run.

Across both series, 23 medians improved twice, 25 regressed twice
and 26 changed direction. For example, on clean tickets the counted
timestamp range alone rose from 13.3 to 14.8 µs in this repeat.
On clean 10M the common term `w0` rose from 4.30 to 5.24 ms counted
and 3.85 to 5.54 ms top-only. After 100 commits the counted rare term
`quasar` rose from 4.23 to 5.02 ms. All three of these 10M searches
were slower in each of the four repeat pairs. The improvement on a
filtered union does not extend to every part of the workload.

### Other engines and builds

The first comparison ran all six orders of Tallyho 0.10, 0.11 and
a development build of 0.12, plus two Tantivy controls. Each version
used its own changed layout. The clean and compacted Tallyho snapshots
were common. These are **counted** times. We include the earlier build
to keep each comparison on the same measurement series.

| Snapshot | 0.10 | 0.11 | 0.12, early | Tantivy |
| --- | ---: | ---: | ---: | ---: |
| Clean tickets, µs | 192.8 | 196.7 | 162.2 | 520.6 |
| Replace one, µs | 189.1 | 197.6 | 165.7 | 521.5 |
| Delete one, µs | 197.6 | 198.0 | 166.7 | 500.1 |
| 100 commits, µs | 551.1 | 582.0 | 569.3 | 1,109.0 |
| Compacted, µs | 548.2 | 529.5 | 439.0 | 589.7 |
| Clean 2M, ms | 14.56 | 14.65 | 14.08 | 22.47 |
| 100 commits, ms | 18.91 | 17.85 | 18.17 | 25.44 |
| Compacted, ms | 14.67 | 15.46 | 13.27 | 21.82 |
| Clean 10M, ms | 75.95 | 69.83 | 66.90 | 117.69 |
| 100 commits, ms | 83.17 | 89.88 | 80.02 | 129.85 |
| Compacted, ms | 72.91 | 69.72 | 68.11 | 109.97 |

We also ran the same development build on the 0.11 files in alternating
pairs. The single replacement took 199.3 → 166.7 µs across ten pairs.
The updated 2M and 10M OR took 16.75 → 16.72 and 82.17 → 75.40 ms
across six pairs each. In a separate six-pair replay after the packed
cosine change, the updated 10M median shifted to 102.52 → 99.41 ms.
Even the unchanged baseline moved considerably between series.

The [native comparator](../../tests/native-tantivy/README.md) prepares
queries and resolves stored IDs outside the search timer. Tallyho
includes planning and returning IDs. The advantage depends on the
query. For example, on updated 10M, Tallyho 0.12 took 7.40 ms for the
counted rare OR against 4.49 ms for Tantivy. On the common single term
`w0`, Tallyho took 16.24 ms counted and 15.87 ms top-only, against
34.98 ms and **1.36 ms** for Tantivy.

### The cost of single precision

Tallyho uses exhaustive scoring for `tantivy_f32`. It bypasses the
usual pruning and specialized intersections. For an unfiltered union
of optional terms in named fields, a [dedicated collector](../../tallyho/precision_union.blood)
can read packed lists and cache a complete contribution for common
frequencies and lengths. It tracks membership separately so a hit
can have a zero score. It adds contributions in request order.

We ran all six orders of the old exhaustive implementation, the new
collector and the usual double-precision engine on the same updated
0.12 files. Each used physical statistics, bucketed lengths and
three repetitions per query. Each cell gives **counted / top-only**
in milliseconds.

| Query | Old f32 | New f32 | f64 |
| --- | ---: | ---: | ---: |
| Tickets, two fields | 3.754 / 3.724 | 1.434 / 1.448 | 0.501 / 0.452 |
| Tickets, two fields + filters | 8.577 / 6.706 | 6.631 / 6.889 | 0.539 / 0.477 |
| 2M, common OR | 309.387 / 306.021 | 74.361 / 72.269 | 14.913 / 14.576 |
| 10M, rare term | 6.240 / 5.940 | 5.277 / 5.208 | 5.364 / 5.349 |
| 10M, common term | 248.701 / 241.873 | 153.920 / 161.613 | 17.320 / 17.216 |
| 10M, rare OR | 184.141 / 184.974 | 27.065 / 27.475 | 4.854 / 4.987 |
| 10M, common OR | 1,541.110 / 1,529.926 | 355.607 / 357.052 | 74.391 / 72.300 |

The new collector handles the unfiltered ticket OR and the ordered
term queries, including the rare ones. It uses packed decoding only
on eligible paged lists of at least 4,096 postings **per segment**.
The common ordered terms can reach that threshold. The rare terms
in the 50,000-row ordered segments and the ticket terms in their
10,000-row segments use the ordinary posting scan. The filtered
ticket query takes the general path throughout.

On the 10M common OR the new collector cut the counted median by
77%, from 1.54 s to 356 ms. That still cost 4.8 times as much as the
ordinary double-precision query with physical statistics. The median
of the process memory peaks on that workload was 180 MiB for old
`f32`, 178 MiB for new `f32` and 178 MiB for `f64`. The top-only
median on filtered tickets rose from 6.71 to 6.89 ms.

## Opening a million-vector index

We rebuilt the clustered [million-vector fixture](ann-011.md) using
0.11. The typed snapshot at generation 101 had 101 segments, 895,369,661
index bytes and a 461,930,045-byte mapped sidecar. Each row held 384
I8 coordinates. For the graph we used quantization, five neighbors and
construction breadth 80. The index and graph stayed unchanged throughout
the reader tests. Every process started afresh after a file pre-read,
so these figures include a deliberate attempt to warm filesystem
caches. Some processes still incurred major page faults.

The public [`open_ann`](../ann.md#open-a-saved-cache) call maps and
checks the graph, opens the typed index, then synchronizes them. An
application that saved a [trusted receipt](../ann.md#reuse-a-verified-pair)
can reuse the matching vectors. It must still open and validate the files.
Without a receipt, Tallyho checks the live embeddings against the graph.
The 0.12 reader decodes fixed-width `Bytes` into row order directly,
checks packed norms and rebases I8 values in lanes. When the expected
graph slot contains the right ID, it avoids an extra lookup. If the ID
differs, it still resolves the slot by ID.

We ran 20 pairs per mode across four 0.12 builds. Each series
balanced which version ran first. The table gives **median seconds**
for 0.11 → 0.12, then the number of pairs where 0.12 was faster.
The pooled row weights every pair equally. These are fresh-process
measurements on a shared machine.

| 0.12 build | Pairs per mode | Ordinary | Faster | With receipt | Faster |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 6 | 10.675 → 9.082 | 6 | 5.793 → 5.546 | 5 |
| Packed cosine | 4 | 9.800 → 8.712 | 3 | 4.787 → 4.279 | 4 |
| Packed terms | 6 | 12.884 → 14.773 | 4 | 6.861 → 6.181 | 4 |
| Final | 2 | 18.265 → 15.790 | 2 | 19.901 → 12.704 | 2 |
| Final, repeat | 2 | 10.956 → 10.008 | 2 | 5.806 → 5.260 | 2 |
| **Pooled** | 20 | 11.278 → 10.036 | 17 | 5.919 → 5.293 | 17 |

The median of the individual percentage changes was
−9.4% for ordinary opening and −8.1% with a receipt.
The largest process high-water marks across the ordinary opens
were 1,411 and 1,410 MiB respectively. All 105 checkpoint
files matched their SHA-256 digests after the tests.

Host load varied. The eight processes in the first final-build
comparison spent 208 CPU seconds in 292 elapsed seconds and incurred
566 major page faults. The repeat used the same two executables,
took 133 CPU seconds in 139 elapsed seconds and had one major fault.
These totals include the searches after each open. The table times
only `open_ann`. In the packed-terms series, the median ordinary open
rose even though 0.12 was faster in four of six pairs.

The [driver](../../bench/ann_scale.blood) also supports `search` and
`reopen`. These open the index **first** to measure each step separately.
Two pairs per mode gave these medians in seconds. Use the table above
for application startup: reversing the open order and using fewer runs
changes the measured cost.

| Mode | Engine | Index | Map and validate | Sync | Sum |
| --- | --- | ---: | ---: | ---: | ---: |
| Ordinary | 0.11 | 3.099 | 2.674 | 7.240 | 13.013 |
| | 0.12 | 2.126 | 1.849 | 5.835 | 9.810 |
| With receipt | 0.11 | 3.032 | 2.403 | 1.323 | 6.759 |
| | 0.12 | 2.425 | 2.253 | 1.164 | 5.842 |

Each reader tested three search modes on 100 queries each, first
unfiltered and then with 10% and 1% eligibility. All 88 readers produced the same nine
result fingerprints. Adaptive `ef=100`
returned the same ordered IDs and score bits as exhaustive search
for **3,000 of 3,000** neighbors, with no fallbacks. We checked the
three exact page digests against the [independent 0.11 scan](ann-011.md#recall-and-latency).

The adaptive search used more work than a fixed breadth of 100.
Unfiltered, it used 11,312 sign seeds and breadth 2,828. With filters,
it scored all eligible graph codes and reranked a subset. Fixed
`ef=100` found 17%, 13.7% and 7% of the exact neighbors, respectively.
At 1% eligibility it returned only 98 of 1,000 requested hits. Even
fixed `ef=1000` found just 39.5%, 37.2% and 30.8%. These results apply
to the clustered fixture. In the [wider 0.11 study](ann-011.md#recall-and-latency),
adaptive search missed five neighbors on unfiltered uniform noise.

## What a small commit costs

Each of 100 commits replaced eight documents and deleted two. All 1,000
affected IDs were distinct. The ticket workload combines text, tags and
a timestamp. The ordered workloads have fixed-width IDs and one text
field with 12–36 random tokens plus special terms.

The [Blood driver](../../tests/updates.blood) times the complete
`commit` or `compact` call. Compaction includes opening the index
again. The [native driver](../../tests/native-tantivy/src/updates.rs)
creates one writer outside the timers and disables automatic merges.
It times deletions, additions and commit together. For compaction
it lists all searchable segments, requests one merge and waits for
it. Both drivers time reader reload separately. Whole-process wall
times include setup.

### Bytes and syncs

A small commit can append a frame to the run in `CURRENT`. Each new
manifest has to carry the earlier frames too. In 0.12 the writer tries
[level-1 zlib](../../tallyho/inline.blood) on runs of at least two
frames. It keeps the result only when the compressed bytes and length
prefix are smaller. Readers check the exact expanded size against the
frame count and the 192 KiB run limit, then validate the original frames.
See [upgrade requirements](../compatibility.md) before writing an index.

Two traces per engine and corpus agreed on the size of every commit.
The first three columns sum successful application file writes over
100 commits. They exclude standard output and say nothing about physical
device writes. The [0.10 counts](performance-011.md#syncs-and-bytes-written)
come from the earlier study on the same input.

| Corpus | 0.10 bytes | 0.11 bytes | 0.12 bytes | Reduction vs 0.11 | Final `CURRENT` bytes, 0.11 → 0.12 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K tickets | 347,597 | 4,237,649 | 1,124,502 | 73.5% | 13,488 → 4,380 |
| 2M | 271,211 | 3,122,333 | 557,771 | 82.1% | 10,162 → 2,299 |
| 10M | 333,500 | 3,184,622 | 621,330 | 80.5% | 10,802 → 2,934 |

Both 0.11 and 0.12 issued **208 syncs**. Steps 25, 49, 73 and 97
published immutable packs and took four syncs apiece; the other 96
took two. The 24-frame limit, pack contents and every segment file
stayed identical. Each final snapshot had 14, 44 or 204 external
segment files, respectively. On 10M documents this saved 2,563,292
bytes of write traffic but only 7,868 bytes of index space. It still
wrote 1.86 times as much as 0.10, which used 400 syncs and 300 files.

### Latency depends on the replay

A cheap missing-term query after each commit isolates the write and
reload work from most of the search cost. In ten alternating pairs
at 10M, pooling 1,000 commits per engine gave these nearest ranks in
milliseconds. Reload is timed separately.

| Engine | Commit p50 | p95 | p99 | Maximum | Reload p50 | Reload p99 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.11 | 3.492 | 6.555 | 8.497 | 11.040 | 1.005 | 2.155 |
| 0.12 | 3.413 | 5.901 | 7.083 | 14.048 | 0.981 | 2.081 |

For the mixed workload the driver ran both collectors on all seven
ticket queries or the first four ordered queries after every commit.
These are the two initial runs in opposite engine order. The table
pools 200 writes per engine for the percentiles. Wall time includes
open, writes, reloads, counted and top-only queries and the driver.

| Corpus | Engine | Commit p50 / p99, ms | Reload p50 / p99, ms | Wall time, s |
| --- | --- | ---: | ---: | ---: |
| 100K | 0.11 | 3.69 / 9.33 | 0.62 / 1.31 | 1.41 / 1.03 |
| | 0.12 | 3.75 / 7.28 | 0.62 / 1.15 | 1.17 / 1.12 |
| | Tantivy | 45.38 / 62.12 | 1.18 / 2.35 | 5.90 / 5.51 |
| 2M | 0.11 | 4.67 / 66.36 | 0.79 / 1.38 | 5.99 / 5.76 |
| | 0.12 | 4.30 / 16.68 | 0.79 / 1.80 | 5.25 / 5.93 |
| | Tantivy | 52.22 / 141.02 | 1.25 / 3.02 | 15.67 / 15.36 |
| 10M | 0.11 | 5.21 / 13.75 | 1.42 / 2.56 | 24.91 / 25.92 |
| | 0.12 | 6.78 / 31.08 | 1.47 / 2.68 | 32.68 / 24.55 |
| | Tantivy | 47.93 / 92.35 | 1.57 / 3.05 | 49.79 / 52.35 |

**Slow commits remain a problem.** A 0.12 commit took 2.252 seconds
at step 72 in the first 10M run. Four more pairs reproduced stalls at
steps 36–38 and 87–90 in two 0.12 runs. Over all six pairs, 0.12 had
eight commits above 100 ms and six above one second, compared with
one and zero in 0.11. The pooled p50 barely moved (6.98 → 7.05 ms),
but p99 rose from 42.8 to 836.9 ms. Total time in the 600 commits
rose from 7.36 to 16.56 seconds. None of the eight slow 0.12 commits
published a pack.

We separately traced eight more 10M pairs with the same mixed queries.
Both versions stalled. Sync calls accounted for 86.3% of all traced
commit time in 0.11 and 92.3% in 0.12. On the slowest 0.11 commit
(4.780 s), the two sync calls took 4.607 s and 171 ms. On the slowest
0.12 commit (4.295 s), they took 814 ms and 3.462 s. The nearest-rank
p50 outside sync calls was 1.069 and 1.053 ms respectively. One 0.11
commit spent 1.335 seconds outside sync calls. Tracing adds overhead;
these observations locate delays in the traced runs. They cannot
explain the separate untraced outliers or establish their cause.

### Repeat on the final driver

We repeated both the cheap-query traces and the untraced mixed
replay twice in opposite orders after changing the scoring code.
The update driver was byte-identical to the one built from the final
engine. All commit byte counts and sync counts, segment contents,
query counts, IDs and scores agreed with the first runs. These are
**p50 / p99 / maximum commit times in ms** on the two additional
mixed runs, pooled across 200 commits per engine at each size.

| Corpus | 0.11 | 0.12 |
| --- | ---: | ---: |
| 100K | 37.166 / 245.460 / 284.466 | 37.768 / 158.267 / 276.646 |
| 2M | 23.637 / 95.159 / 206.737 | 22.879 / 102.529 / 179.154 |
| 10M | 19.542 / 57.022 / 74.115 | 22.820 / 81.147 / 248.600 |

In the repeat, neither version took a second on any commit. Both
ran much more slowly overall than in the first two runs. For example,
the 100K median rose from under 4 ms to over 37 ms on each version.
One of the 10M control processes incurred 1,665 major page faults.

Pooling the first eight untraced pairs gave a median of 9.30 ms on
0.11 and 8.78 ms on 0.12. The p99 rose from 52.9 to 248.6 ms.

### Ten pairs of mixed runs at 10M

We ran two final pairs on the same 10M workload, reversing the
order for the second pair. The four processes had eight major page
faults in total. The 0.12 writer took **4.854 s at step 60** in the
first pair. The spike occurred between pack publications. The final
files and the result of every query still matched the earlier runs
for each version.

| Trials, 10M | Engine | Commit p50 / p99 / max, ms | Over 100 ms | Over 1 s | Total commit time, s |
| --- | --- | ---: | ---: | ---: | ---: |
| Final two pairs | 0.11 | 12.86 / 36.79 / 131.15 | 1 | 0 | 2.91 |
|  | 0.12 | 15.24 / 68.63 / 4,854.37 | 2 | 1 | 8.96 |
| All ten pairs | 0.11 | 10.10 / 51.73 / 754.04 | 2 | 0 | 14.75 |
|  | 0.12 | 10.58 / 248.60 / 4,854.37 | 12 | 7 | 30.85 |

The pooled p99 rose from **51.73 to 248.60 ms**. In each of the ten
untraced pairs, 0.12 also had a higher p99 within the run (the second
slowest of 100 commits). It spent more total time in commits in
eight pairs. The seven 0.12 commits over a second occurred in four
runs and accounted for 14.15 s of the 30.85 s total. None of its 12
commits over 100 ms published a pack.

The separate traced runs gave a different pattern: 0.12 had a lower
p99 within six of eight pairs. Their pooled p99 still rose, from
74.06 to 98.83 ms. These measurements do not isolate the effect of
compression on sync latency. On this host, fewer bytes written did
not make the mixed workload's slowest commits more predictable.

## Compaction

The [compactor](../../tallyho/compaction.blood) can copy coded rows
without first rebuilding their text fields. Here each cell gives
**first order / reverse order**. In the first run each engine started
from its own updated layout. In the repeat both Tallyho versions used
copies of the same 0.11 input. Native Tantivy used its own updated
index in both orders. RSS is the peak for the whole process.

| Corpus | Engine | Segments, updated → compacted | Compact, s | Reload, ms | RSS, MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K | 0.11 | 110 → 4 | 1.536 / 1.610 | 10.3 / 9.8 | 79 / 79 |
| | 0.12 | 110 → 4 | 1.553 / 1.566 | 8.0 / 11.1 | 79 / 79 |
| | Tantivy | 103 → 1 | 0.559 / 0.494 | 9.2 / 9.9 | 44 / 45 |
| 2M | 0.11 | 140 → 23 | 7.914 / 7.542 | 36.9 / 35.9 | 225 / 225 |
| | 0.12 | 140 → 23 | 6.114 / 6.506 | 56.4 / 33.8 | 202 / 205 |
| | Tantivy | 105 → 1 | 7.172 / 7.207 | 49.1 / 27.4 | 284 / 284 |
| 10M | 0.11 | 300 → 115 | 44.716 / 38.784 | 549.4 / 400.1 | 765 / 728 |
| | 0.12 | 300 → 115 | 31.795 / 37.650 | 590.9 / 427.2 | 738 / 737 |
| | Tantivy | 104 → 1 | 42.372 / 38.695 | 121.2 / 116.6 | 1,240 / 1,335 |

The two Tallyho versions produced byte-identical compacted files at all
three sizes. The gain on 10M narrowed from 12.9 seconds to 1.1 seconds
on the common input. Reload got slower in both orders. The earlier
[0.11 measurements](performance-011.md#compaction) were faster for
both 0.11 and Tantivy at 10M. Two orders on a shared machine cannot
establish a stable lead.

## Where Tantivy rankings differ

The [optional mode](../scoring.md#tantivy-comparisons) separates three
choices. `tantivy_stats` includes physical rows in field and term
statistics. `tantivy_norms` buckets the document length. `tantivy_f32`
uses single-precision BM25 for flat, unboosted terms and phrases. Enable
all three for this comparison. Applications that need their previous
scores should keep their previous settings.

### Complete rankings

We compared **every match** with the native Tantivy 0.26.2 scorer,
including scores below the page cutoff. The [Blood driver](../../tests/ranked.blood)
checked membership, counted hits and top-only hits. The [native audit](../../tests/native-tantivy/src/ranking.rs)
joined on stored ID, checked its own collectors and sorted both complete
lists by score, then ID. A strict reversal is a pair ordered in opposite
directions. A tie in either engine does not count.

Across 72 controls, **all 552 canonical ID lists agreed** at a limit
of 20. The controls counted 782,258,218 matches, including repeated
queries and snapshots. All 27 double-precision score streams reproduced
the [0.11 digests](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-011.json) over 293,345,947 matches.
They use bucketed lengths and either live or physical statistics.
The unbucketed controls on the updated snapshots are separate.

The table compares physical statistics and bucketed lengths in both
precisions. “Exact” counts scores equal to the widened Tantivy result.
The last column reverses clause order in both engines. All totals include
the filter and fuzzy controls where present. The fuzzy prefix stays
in double precision. The data also give text-only BM25 totals.

| Corpus | Snapshot | Exact, f32 / matches | Reversed pairs, f64 | f32 | f32, opposite order |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K | Clean | 144,091 / 144,091 | 0 | 0 | 0 |
| | Replace one | 144,091 / 144,091 | 0 | 0 | 0 |
| | Delete one | 144,088 / 144,088 | 0 | 0 | 0 |
| | 100 commits | 145,140 / 145,140 | 0 | 0 | 0 |
| | Compacted | 105,378 / 145,140 | 500,656 | 500,692 | 500,692 |
| 2M | Clean | 5,404,995 / 5,407,186 | 6,309 | 0 | 0 |
| | Replace one | 5,404,897 / 5,407,186 | 33,396 | 0 | 2 |
| | Delete one | 5,404,992 / 5,407,183 | 6,309 | 0 | 0 |
| | 100 commits | 5,404,850 / 5,407,168 | 4,698 | 0 | 0 |
| | Compacted | 5,407,138 / 5,407,168 | 21,388 | 0 | 0 |
| 10M | Clean | 16,370,733 / 27,042,272 | 3,107,926 | 2,397 | 16 |
| | Replace one | 16,381,552 / 27,042,272 | 2,082,662 | 39,800 | 0 |
| | Delete one | 16,370,731 / 27,042,269 | 3,107,926 | 2,397 | 16 |
| | 100 commits | 27,041,199 / 27,042,247 | 452,966 | 0 | 0 |
| | Compacted | 27,042,117 / 27,042,247 | 73,757 | 0 | 0 |

With physical statistics and bucketed lengths, all forward
single-precision differences on the ordered corpora were within two
steps between neighboring `f32` values. Using live statistics, the
largest gap after 100 commits was 3,914 steps at 2M and 300 at 10M.
At 10M the same live statistics with bucketed lengths gave 41,633,144
reversals in double precision and 41,173,148 in single precision.
Physical statistics reduced these to 452,966 and zero respectively.
On updated tickets using physical statistics without bucketing, even
single precision had 1,371,239 reversals. These switches address
different sources of disagreement.

### Three causes to check

1. **Token totals after a merge.** Compacted tickets had 99,800 live
   rows. Tantivy reported 5,468,034 tokens for `body`. Repeating its
   audit with the exact token totals (5,569,941 for `body`) restored
   all 145,140 scores and removed every reversal in both orders.
   The ordered corpora had matching totals. The
   [diagnostic override](../../tests/native-tantivy/README.md#check-every-matching-score)
   affects only the reference run. Tallyho continues to use exact totals.
2. **The logarithm.** On clean 10M, `w0` occurred in 9,683,981 rows.
   With rounding at each arithmetic step, the input to the IDF logarithm
   had bits `0x3f842d53`. The host's `logf` returned `0x3d0387e7`;
   Blood's rounded double returned `0x3d0387e8`. The latter is closer
   to the high-precision value `0.032112030644719234…`. In a disposable
   build we substituted the host result for just that input. Matches
   with equal scores rose to 27,041,317 of 27,042,272, and all 2,397
   forward reversals disappeared. The opposite order still had 16.
   No lookup or special case entered the engine.
3. **Order of addition.** Tallyho adds contributions in request order.
   Tantivy can move scorers as they finish, and its two collectors can
   round different sums. Four terms suffice for a one-step change.
   The JSON includes the first strict reversal per affected query,
   the scores of individual clauses where available, and their sum
   rounded after each addition. A separate seek for each clause does
   not reproduce every traversal order.

### Ordinary collectors

For 3,240 fixed, mixed and compaction pages, the ordinary counted
collectors of Tallyho and Tantivy returned the same set of IDs on 869
pages and the same order on 242. These runs used Tallyho's live
statistics, double precision and bucketed lengths. The ordinary
Tantivy collector breaks ties by its document addresses. Re-sorting
only the returned hits cannot recover an ID already lost at the cutoff.

Comparing Tantivy with itself, counted and top-only results were
identical on 2,866 pages. Of 64,778 shared hits, 802 differed by one
`f32` step. On 22 pages the set of IDs changed. The same 11 steps
in both 10M mixed runs accounted for all 22 changes.

We replayed all 101 states of that four-term OR with limits 20 and 100.
At each affected step the counted collector tied `d09108336` and
`d07180252` in places 20 and 21. Top-only scoring at limit 100 lowered
the former by one step six times and raised the latter by one step
five times. At limit 20, the latter displaced the former every time.
Full audits at steps 10 and 21 confirmed the ties in the unpruned
scorer and found no strict reversal against Tallyho in single precision.
The measured cutoff differences are compatible with that rounding
behavior. Exact reproduction of native collector order remains outside
the contract.

## Compatibility and recovery

**Upgrade all readers and writers before writing or compacting.** A
0.12 reader can open a 0.11 index directly. Once a run is compressed,
the `0x80000` bit on `CURRENT` makes 0.11 refuse it. In the
[cross-platform test](../../tests/cross_platform.py), 0.11 refused
verification, append, compaction and garbage collection without changing
any file. It could read the fixture again after full compaction removed
the guard. Other guards may still apply. An older client can also ignore
an unfamiliar query field, including `tantivy_f32` and `answer`. See
[compatibility and upgrades](../compatibility.md).

- **Engine.** The workspace passed 2,317 tests, the optimized
  engine and benchmark passed 1,608 tests, and all four optional
  hard-limit and semantic tests passed. Verdict caching was disabled.
  One ANN test exceeded the 30-second timeout on the first workspace
  run. It passed alone in 13.2 s with the default limit. We gave that
  test 120 s on both full reruns. It took 9.7 s in the workspace and
  2.4 s optimized. Check and lint completed with 22 project
  advisories and 52 dependency advisories.
- **Linux.** The [integration suite](../../checks.nix) checked 280 oracle
  pages, 140 expression search/top pairs, recovery and CLI tools.
  Native x86-64 and emulated ARM64 passed migration and exchanged
  indexes in both directions. Cases included graph edits, compressed
  runs, old passage catalogs, packed cosine and score rounding.
- **Tantivy.** All 27 optional comparisons with the 0.26.2 Python
  binding passed their assertions, including the two [known JSON
  differences](../json-conformance.md#differences-checked-separately).
  A native Rust check matched 45 JSON phrases with two predicates,
  checking 243 scores and frequencies. The locked Rust comparison
  tools passed 13 tests, formatting and Clippy.
- **Durability.** The [stress suite](../stress.md) completed 500 rounds
  with three writers, 12,000 batches, 8,000 concurrent reads and 501
  compactions. All 1,060 live rows matched at generation 12,502.
  Ten process kills exercised publication and recovery, including
  compressed runs and pack installation. The suite also checked five
  types of corruption. The kernel kept running during the kills.
  The tests cannot establish what happens after a power cut.
- **Consumer.** An unchanged Blood application passed its integration
  suite and 69 optimized tests on synthetic data. Four writer sequences
  crossed versions and architectures. The four builds agreed on all
  192 pages and metadata through 24 writes, edits, deletions and
  rebuilds. All 768 cached reads and 96 no-change refreshes preserved
  the manifest and segments. The example had at most six segments,
  below the threshold for inline runs.
- **Binaries.** Nix and manual builds produced identical static Linux
  CLIs and an identical x86-64 benchmark. The CLI grew from 5,828,752
  to 5,892,112 bytes on x86-64 and from 4,818,304 to 4,869,856 bytes
  on ARM64. Neither Linux CLI had any Nix store references. The ARM64
  tests ran under QEMU Cortex-A53. The [target helper](../../nix/target.nix)
  evaluated 18 combinations of build host, target and optimization.
  Pinned nixpkgs rejects an Intel Mac build host.
- **Mac targets.** Blood emitted 216 LLVM modules per target.
  Each matched its manifest digest. Clang 21.1.8 compiled the modules
  and LLD linked diagnostic Mach-O libraries for macOS 15.0, with
  full LTO on Intel. The links allowed unresolved system imports.
  We could not link or run an application without an Apple SDK and
  macOS environment.

## Reproduce

1. Build on a trusted Linux checkout using the [pinned toolchain](../compatibility.md#build-targets)
   and the [benchmark recipe](../../bench.nix). We used Blood 0.0.23
   from `grisetio/blood-nix` v0.4.1, static musl, generic CPU, release
   optimization 3, LTO off. Build the [locked Rust reference](../../tests/native-tantivy/README.md)
   in release mode with Rust 1.97.1 and Tantivy 0.26.2. The JSON gives
   executable hashes, local revisions and the comparisons made on
   each build.
2. Start from the [full ranking example](../../tests/native-tantivy/README.md#check-every-matching-score)
   with `replay=1`. Use `fixture=multi size=100000`, then
   `fixture=ordered` with `size=2000000` and `size=10000000`. The data
   label them `multi`, `ordered` and `large`. Keep the script's cleanup
   trap. Make copies and run the additional steps **inside** its
   subshell, before the next change to an index. Use 0.11 (`57146fa`)
   for the clean Tallyho indexes. Build the 0.12 ranking driver against
   0.12: the 0.11 query type lacks `tantivy_f32`. From 0.12, set `old`
   to the absolute path of the 0.11 checkout and use these assignments
   in place of the example's `build` calls:

   ```sh
   bench=$(nix-build --no-out-link bench.nix --arg src "$old")
   ranked=$(nix-build --no-out-link bench.nix --argstr driver ranked)/bin/ranked-static
   changes=$(nix-build --no-out-link bench.nix --argstr driver changes)/bin/changes-static
   updates=$(nix-build --no-out-link bench.nix --argstr driver updates)/bin/updates-static
   ```

   For the 0.11 update and ranking controls build the drivers from
   **that checkout** too. Use fresh copies for [isolated edits](performance-09.md#repeat-a-single-change),
   the 100-commit replay and compaction. The stream and mutation hashes
   match [the earlier input](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-011.json). For the fixed read
   and isolated edit request hashes use `jq -cj` to suppress the final
   newline. Physical row counts depend on which segments have survivors.
3. For each snapshot, pass the request and one membership mask per
   query to `ranked-static`. Pass its binary score stream and the
   request to `native-tantivy audit`. Both use the same live ID file
   after edits. Audit all seven ticket queries and all eight ordered
   probes. Set `tantivy_norms: true` for the main runs and add
   `tantivy_stats: true` for physical counts. On the clean snapshot
   both counts agree. For single precision set `tantivy_f32: true`
   on every query except the fuzzy prefix. Reverse the clause array
   in both engines for the order control. The `raw` controls set
   `tantivy_norms: false` explicitly. The `override` runs supply exact
   token totals to the native audit after compaction.
4. Generate the fixed and cheap requests from `mixed` inside the
   example. These commands reproduce the exact bytes for each size.

   ```bash
   case "$size" in
     100000)   reps=101 ;;
     2000000)  reps=11 ;;
     10000000) reps=5 ;;
   esac
   jq -cj --argjson repeats "$reps" '{queries,repeats:$repeats}' \
     "$work/mixed" > "$work/read"
   jq -cj '.queries=[{"limit":1,"tantivy_norms":true,"clauses":[
     {"field":"body","kind":"term","text":"absenttallyhoprobe"}
   ]}]' "$work/mixed" > "$work/cheap"
   ```

   Pass `read` on stdin to each version's `bench-static --json INDEX`
   and to `native-tantivy read INDEX` (`multi-read` for tickets).
   This keeps seven ticket queries and the first four ordered probes.
   The separate arithmetic timing uses only Blood, three repetitions
   and physical statistics. Ticket `multi-read` rejects `tantivy_stats`
   and `tantivy_f32`. For single-precision audits, transform the
   full `queries` request as follows, substituting the corresponding
   request with live IDs after edits:

   ```bash
   jq -cj '.queries |= map(.tantivy_stats=true |
     if any(.clauses[]; .kind=="fuzzy_prefix") then .
     else .tantivy_f32=true end)' "$work/queries" > "$work/f32"
   audit "$work/f32" "$work" "$work/f32.scores"
   ```

   That `audit` invocation uses the clean index and masks. After a
   mixed replay use `"$work/changed"` as its second argument. Keep
   each input paired with its own snapshot and live ID file.
5. For writes, use `cheap` or `mixed` on stdin to `updates-static`
   on a fresh copy. Use the [0.11 tracing command](performance-011.md#reproduce)
   on the same inputs. For cheap-query traces run 0.12 then 0.11,
   then reverse the order. For untraced cheap queries run 0.11, 0.12,
   0.12, 0.11 five times. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-012.json) list the
   order of each series of mixed runs. Use nearest ranks on pooled
   commit times and within each run for the paired comparison.
6. For vectors follow the [million-vector example](../ann-benchmark.md#reuse-a-million-vector-fixture).
   Start with 999,000 rows, grow to one million, generate exact truth,
   save a checkpoint and keep the `full` directory and receipt until
   the comparisons finish. To time the same public call on 0.11, use
   `bench/ann_scale.blood` and `bench/ann_scale_tests.blood` from
   `f7ec04b` on the older engine. Alternate engines within pairs for
   each mode and pre-read the same files before each process. Check
   `pages_blake3` for each search configuration and verify the files
   again after the last run.

The host was an Intel Core Ultra 7 356H running x86-64 Linux 7.3.8 on
Btrfs. Fixed reads used CPU 6. Update replays, traces, compactions and
paired vector readers used CPU 5. The graph build used CPU 10. We capped
each timed process at 6,471,680 KiB of address space. Other work ran
on this machine. A pre-read cannot guarantee that all pages stayed
resident. Compare within a series; run-to-run variation can exceed
the differences between engines.

### Which builds the measurements use

The [performance data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-012.json) give the revisions, source
differences for intermediate builds, binary hashes and timing samples.
The 0.11 baseline is `57146fa`. Its engine files stayed unchanged
when we added the timer for the public ANN call. We used three later
0.12 revisions to check the early measurements:

- `9ba5b01` reads packed cosine vectors directly.
- `837bb6e` adds packed term unions for single precision.
- `9930fc1` corrects the comparison of padded hours in answer evidence.

The last change left the standalone ranking and update drivers
byte-identical. We repeated searches with the final benchmark, which
includes the answer code. The [retrieval study](retrieval-012.md#changes-after-the-freeze)
checks all three builds against the frozen quality comparison.
The [ranking data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-012.json) include the complete-stream
fingerprints and collector differences. The [ANN data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ann-012.json)
include each paired open, first search, memory use and recall.
