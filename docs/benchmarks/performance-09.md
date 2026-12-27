# Search after updates in Tallyho 0.9

After one replacement on 100,000 tickets, a counted search combining
text, two tags and a time range took **0.249 ms**, down from
**5.361 ms** in 0.8. The same query took 0.245 ms on a
clean 0.9 index. After one deletion it took 0.252 ms.

With ten million documents and 100 commits, counted search latency at p50
for `w0 OR w1 OR w2 OR w3` fell from **558.852 to 72.471 ms**.
The [full score check](#counts-pages-and-scores) found identical
0.8 and 0.9 rankings and scores across all 27 streams.

## One change

Each cell shows median **clean / one replacement / one deletion** in
milliseconds, with counts and a limit of 20. Both changes start from
the clean index and target `d00050001`. The replacement changes one
unqueried body token (`ticket50001` on tickets, `w14` on the ordered
corpus) to `edited50001`. The ticket OR searches for
`title:deploy OR body:timeout`. The combined query adds `repo=db`,
`owner=a` and `stamp` from 50,000 through 99,999. The changed ticket
has `repo=api` and `owner=b`, so it fails both tag filters. The
combined query matches the same 2,620 tickets in all three snapshots.

| Query | 0.8 | 0.9 | Tantivy |
| --- | ---: | ---: | ---: |
| Tickets, title | 0.052 / 0.716 / 0.717 | 0.057 / 0.053 / 0.069 | 0.061 / 0.067 / 0.063 |
| Tickets, body | 0.042 / 0.489 / 0.485 | 0.043 / 0.046 / 0.046 | 0.047 / 0.056 / 0.054 |
| Tickets, phrase | 0.721 / 0.784 / 0.771 | 0.722 / 0.788 / 0.778 | 1.364 / 1.428 / 1.412 |
| Tickets, cross-field OR | 0.203 / 1.344 / 1.338 | 0.225 / 0.231 / 0.233 | 0.179 / 0.191 / 0.193 |
| Tickets, tags | 0.027 / 0.044 / 0.044 | 0.027 / 0.028 / 0.028 | 0.357 / 0.364 / 0.371 |
| Tickets, time | 0.015 / 0.033 / 0.033 | 0.013 / 0.015 / 0.014 | 0.355 / 0.354 / 0.354 |
| Tickets, combined | 0.208 / 5.361 / 5.301 | 0.245 / 0.249 / 0.252 | 0.481 / 0.493 / 0.489 |
| 2M, `w0` | 0.167 / 27.446 / 27.184 | 0.156 / 0.801 / 0.566 | 5.547 / 5.541 / 5.734 |
| 2M, four-term OR | 13.190 / 76.846 / 76.731 | 13.366 / 13.268 / 13.108 | 23.742 / 22.154 / 21.407 |
| 10M, `w0` | 1.226 / 136.052 / 136.289 | 0.939 / 6.146 / 5.993 | 26.897 / 28.207 / 28.215 |
| 10M, four-term OR | 63.617 / 379.154 / 379.080 | 64.653 / 64.286 / 64.180 | 118.686 / 110.244 / 116.897 |

Each engine opens each snapshot in a fresh process, with index files
read through first. Each query and collector has a separate first call
followed by 101 timed repeats for tickets, 11 at 2M and five at 10M.
The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-09.json) include the first calls and top-only
times. At five repeats p95 and p99 both equal the maximum.

The effect depends on the query. The 10M four-term OR stayed close to
its clean time in 0.9. The common single term `w0` still cost more
after a replacement: 6.146 ms versus 0.939 ms clean.
After an edit the reader checks the primary [posting list](../impact.md)
even when the impact summary supplies enough hits.

[Ordered scoring](../execution.md#competitive-eligibility) keeps the
original segments in ID order, masks replaced and deleted rows and
shares BM25 statistics with the newer segments. The two sets of rows
compete for one page. Ties can require temporary numbered IDs. Only
returned hits keep owned IDs. First use can cost more because the
reader checks positions in affected lists.

**Clean-index trade-off.** The combined query was slower on clean
tickets in 0.9. To check for an ordering effect, we repeated all three
snapshots six times, using each possible order of the three Tallyho
builds once. This added 54 processes. Here are the medians of their
per-process medians for that counted query, in ms:

| Build | Clean | Replacement | Deletion |
| --- | ---: | ---: | ---: |
| 0.8 | 0.210 | 5.329 | 5.330 |
| 0.9 (`26232d7`) | 0.247 | 0.252 | 0.251 |
| 0.9 (`3a56897`) | 0.248 | 0.249 | 0.249 |

The single-edit penalty in 0.8 persisted across the repetitions.
For this workload 0.9 kept the edited and deleted cases close to
its clean-index time. The final build's clean median was about
18% higher than 0.8. The 54 runs replace an earlier series in
which the shared cgroup reported full memory stalls for up to
9.85% of one process interval.

## Search after each commit

Each of 100 commits replaces eight rows and deletes two. The 1,000
affected IDs are distinct. One reader reloads and executes each query
once with a count and once without, in that order. The second call can
benefit from the first. The table shows **p50 / p95 / p99 in ms**:
observations 50, 95 and 99 of each sorted series, excluding the initial
open. Writes and reads alternate serially.

| Query | Count | 0.8 | 0.9 | Tantivy |
| --- | --- | ---: | ---: | ---: |
| Tickets, combined | Yes | 5.80 / 6.10 / 6.32 | 0.53 / 0.75 / 0.78 | 0.85 / 1.14 / 1.26 |
| Tickets, combined | No | 5.75 / 6.15 / 6.32 | 0.50 / 0.65 / 0.73 | 0.82 / 1.11 / 1.15 |
| 2M, four-term OR | Yes | 112.04 / 113.51 / 127.44 | 15.09 / 15.70 / 15.85 | 22.78 / 24.66 / 24.95 |
| 2M, four-term OR | No | 113.81 / 115.12 / 115.84 | 14.95 / 15.56 / 15.73 | 54.32 / 54.98 / 55.65 |
| 10M, `quasar` | Yes | 5.20 / 5.76 / 6.26 | 3.60 / 4.68 / 5.14 | 2.35 / 2.94 / 3.08 |
| 10M, `quasar` | No | 4.15 / 5.66 / 5.78 | 2.57 / 3.56 / 3.86 | 1.63 / 1.97 / 2.01 |
| 10M, `w0` | Yes | 214.71 / 219.68 / 229.59 | 10.04 / 11.34 / 16.24 | 79.99 / 90.16 / 96.28 |
| 10M, `w0` | No | 214.91 / 220.88 / 222.56 | 9.84 / 10.20 / 10.60 | 2.02 / 2.30 / 2.56 |
| 10M, rare OR | Yes | 18.95 / 19.84 / 19.93 | 5.54 / 5.74 / 5.86 | 5.70 / 6.69 / 7.11 |
| 10M, rare OR | No | 19.17 / 19.62 / 19.87 | 5.13 / 5.37 / 5.60 | 8.46 / 9.25 / 9.76 |
| 10M, four-term OR | Yes | 558.85 / 572.87 / 582.54 | 72.47 / 73.45 / 89.51 | 125.07 / 137.40 / 148.12 |
| 10M, four-term OR | No | 558.36 / 570.46 / 572.61 | 72.09 / 73.31 / 73.63 | 266.09 / 271.83 / 282.79 |

The rare OR is `quasar OR nebula OR pulsar`. The final combined ticket
count was 2,692. The four-term OR matched
1,996,811 and 9,984,861 documents after the last commit.

The dense four-term OR was 7.7× faster in 0.9 than in 0.8 at 10M.
It still cost more near the end of the run: the median over the first
ten commits was 68.5 ms, compared with 73.2 ms over the last ten.
The counted `quasar` query grew from 2.12 to 4.36 ms on the same
comparison. Tantivy was faster for `quasar` and for the common
single term without a count. Tallyho was faster for the counted
common term and for both versions of the four-term OR.

[Tallyho](../../tests/updates.blood) times planning, search and returning
IDs. It uses `tantivy_norms` with live statistics.
[Native Tantivy 0.26.2](../../tests/native-tantivy/src/updates.rs)
builds the query and collector before the timer, uses its own statistics
and retrieves stored IDs afterward. Neither search timer fetches the
full documents for display.

## Writes and compaction

Commit and reload show the same percentiles in ms. Mixed wall time and
peak RSS cover the whole process, including preflight validation, all
queries, mapped pages touched and result buffering. Each final index
contains 200 fewer live documents. For updates, Tantivy uses a single
writer thread, a 128 MB budget, manual reloads and no automatic merges.
Its write timer includes deleting old IDs, adding rows and committing.
Tallyho times `commit` and `reload_if_changed` separately.

| Corpus | Engine | Commit, ms | Reload, ms | Mixed wall, s | Peak RSS, KiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K tickets | 0.8 | 5.60 / 6.05 / 7.27 | 0.32 / 0.48 / 0.49 | 2.816 | 25,700 |
| 100K tickets | 0.9 | 5.32 / 5.82 / 5.93 | 0.31 / 0.47 / 0.48 | 1.185 | 35,124 |
| 100K tickets | Tantivy | 39.67 / 45.85 / 58.49 | 0.95 / 1.55 / 1.70 | 5.031 | 63,104 |
| 2M | 0.8 | 9.23 / 94.05 / 104.73 | 0.49 / 1.10 / 1.18 | 35.273 | 41,364 |
| 2M | 0.9 | 5.54 / 6.20 / 16.05 | 0.46 / 0.59 / 0.61 | 4.379 | 41,764 |
| 2M | Tantivy | 44.42 / 59.98 / 73.53 | 0.95 / 1.47 / 1.54 | 13.550 | 80,552 |
| 10M | 0.8 | 9.40 / 11.00 / 17.31 | 0.95 / 1.08 / 1.16 | 157.068 | 180,308 |
| 10M | 0.9 | 29.20 / 43.98 / 198.76 | 1.19 / 1.95 / 2.13 | 21.698 | 182,208 |
| 10M | Tantivy | 172.11 / 222.27 / 230.84 | 1.87 / 3.63 / 3.82 | 61.983 | 137,344 |

A fresh process opened a copy of each updated index, searched, compacted
once, reloaded and searched again. The table shows the time spent
compacting, its subsequent reload and peak RSS for that process.
[Tallyho](../../tallyho/merge.blood) rewrites live rows in chunks;
Tantivy merges the searchable segments into one.

| Corpus | Engine | Clean → updated → compacted | Compact, s | Reload, ms | Peak RSS, KiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K tickets | 0.8 | 10 → 110 → 4 | 1.504 | 7.797 | 80,172 |
| 100K tickets | 0.9 | 10 → 110 → 4 | 1.477 | 8.091 | 80,292 |
| 100K tickets | Tantivy | 3 → 103 → 1 | 0.477 | 8.633 | 45,580 |
| 2M | 0.8 | 40 → 140 → 23 | 13.201 | 35.168 | 219,632 |
| 2M | 0.9 | 40 → 140 → 23 | 12.646 | 34.061 | 219,780 |
| 2M | Tantivy | 5 → 105 → 1 | 6.268 | 20.658 | 291,128 |
| 10M | 0.8 | 200 → 300 → 115 | 71.426 | 157.530 | 766,456 |
| 10M | 0.9 | 200 → 300 → 115 | 64.363 | 152.288 | 771,588 |
| 10M | Tantivy | 4 → 104 → 1 | 29.835 | 58.675 | 1,420,544 |

### How much did write latency vary?

On 10M, 0.9 had a slower commit p50 than 0.8 in the main replay,
and one commit took 606.516 ms. We repeated the complete 100-commit
run on fresh copies with the same four queries, reversing engine
order to 0.8, Tantivy, 0.9. The columns in ms give p50 / p95 / p99.
The OR includes a count.

| Engine | Commit, ms | Max commit, s | Reload, ms | Four-term OR, ms | Mixed wall, s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.8 | 9.72 / 46.20 / 540.96 | 4.677 | 1.03 / 1.81 / 2.38 | 562.06 / 578.49 / 584.40 | 164.729 |
| 0.9 | 21.51 / 61.26 / 83.41 | 0.451 | 1.04 / 1.59 / 1.81 | 72.60 / 75.65 / 77.36 | 21.534 |
| Tantivy | 142.89 / 316.80 / 492.51 | 6.782 | 1.41 / 2.51 / 2.89 | 113.14 / 127.50 / 131.43 | 63.834 |

The higher 0.9 commit p50 persisted in reverse order. Its median over
the first ten commits rose from 8.38 ms to 36.71 ms over the last ten,
similar to 8.57 and 36.22 ms in the main replay. The counted OR stayed
near 72.5 ms at p50. Individual write times varied more: both 0.8 and
Tantivy had a commit over four seconds in the second replay. During
the 0.8 process, the shared cgroup swapped in 15 pages and swapped
out 1,111. Full memory stalls accounted for less than 0.21% of each
process interval. These counters cannot identify the cause of the
longest writes.

Both Tallyho builds reproduced every count, ID and score in the main
replay. Both Tantivy collectors repeated their own score sequences.
Each chose different tied IDs on 79 `quasar` pages and 24 rare OR pages.
All changed IDs were eligible and tied at the cutoff.

We also ran the same writes with just one query, `quasar`, with and
without a count. Each of the six possible engine orders ran once, for
18 more processes. Each process began with a fresh copy. The first
column of times gives the median of the six per-process percentiles,
in ms. The ranges show how much those percentiles varied.

| Engine | Commit p50 / p95 / p99 | Range of p50 | Range of p99 |
| --- | ---: | ---: | ---: |
| 0.8 | 6.04 / 7.38 / 9.61 | 5.64–6.82 | 7.58–20.87 |
| 0.9 | 5.88 / 8.54 / 10.21 | 5.72–6.61 | 7.31–16.82 |
| Tantivy | 40.23 / 64.55 / 79.32 | 33.67–54.17 | 57.10–94.31 |

With fewer queries the two Tallyho builds had overlapping commit
times. These runs change the time between writes. They cannot isolate
the cause of the slower commits in the main replay. The JSON keeps
both full replays and all 18 shorter runs separately.

Every shorter run matched the expected count at every step. Tallyho
repeated the same ordered IDs and scores. Tantivy's two collectors
agreed on each page. Compared with its first full replay, Tantivy
selected different tied IDs on 422 of 606 pages, including initial
opens. All scores on each page were equal. All 60 distinct IDs still
matched the query at the step when they appeared and had tied for
the highest score in the clean Tallyho audit.

## Building ten million documents

A separate run per engine consumed the same 1,647,903,439-byte JSON
stream: 246,214,825 tokens and 200 batches of 50,000 rows. Input was
read through before timing. Wall time includes input, JSON decoding,
commits and any automatic merges. CPU time is user plus system time.
Bytes are logical regular file lengths after the build.

| Engine | Wall, s | CPU, s | Peak RSS, KiB | Segments | Index bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.8 | 65.981 | 39.50 | 58,500 | 200 | 1,228,257,802 |
| 0.9 | 49.640 | 43.81 | 58,484 | 200 | 1,228,257,802 |
| Tantivy | 101.664 | 97.06 | 554,044 | 4 | 1,302,804,514 |

Both Tallyho builds produced byte-identical segments and manifests.
All eight query counts agreed on the fresh indexes. Native merges can
leave a different number of segments between runs. Single build and
compaction times are sensitive to filesystem activity.

A second pair of builds ran in reverse order, using `3a56897` and
`f6f1b88` on the same CPU. The 0.9 run took 68.681 s and the
0.8 run took 61.620 s. Each reproduced the original manifest,
all 200 segment files, and all eight counts, ordered pages and scores.
The difference between the two runs of each version illustrates how
much these single timings can vary.

## Counts, pages and scores

All 1,545 probes per engine, including the initial opens and compaction
checks, matched the expected totals. Both Tallyho versions returned the
same ordered IDs and scores with and without a count. The native counted
collector chose the same set of IDs as Tallyho on 370 probes and the
same order on 109. The two native collectors chose different sets on
11 probes, all on the 10M four-term OR.

In each of these 11 cases the counted page included `d09108336` and
the top-only page included `d07180252`. They shared the other 19 IDs.
Each differing hit scored exactly at its own collector's cutoff. Six
cutoffs were equal and five were one `f32` step apart. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-09.json)
record the commit numbers and both scores under
`dense_or_collector_differences`.

The [separate audit](../../tests/native-tantivy/README.md#check-every-matching-score)
covered all seven ticket and eight ordered queries, including phrases,
fuzzy prefix and miss on the ordered indexes. It checked the clean
snapshot, isolated replacement and deletion, final mixed snapshot and
compacted index. Changed snapshots used both live and physical Tallyho
statistics. The latter include obsolete rows in segments with survivors.

- **0.8 versus 0.9:** all 27 binary score streams matched byte for byte,
  covering 293,345,947 query and matching-ID pairs. Compaction preserved
  the live scores. The timed final pages agreed with the live audits.
- **Tallyho versus Tantivy:** membership agreed. Breaking score ties by
  ascending ID on both sides gave identical top-20 ID lists in all
  207 comparisons, including empty results. Scores and deeper rankings
  differed. The table counts pairs ranked in opposite orders,
  excluding ties in either engine.
  The first numeric column counts matches across all nine audits per
  corpus, so a given ID can appear more than once. The last column
  counts all pairs with distinct scores in both engines after compaction.

| Corpus | Matches | Mixed live | Mixed physical | Compacted live | Strict pairs, compacted |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K tickets | 1,301,009 | 86 | 0 | 500,656 | 809,079,868 |
| 2M | 48,664,596 | 7,448,386 | 4,656 | 21,388 | 3,978,150,648,056 |
| 10M | 243,380,342 | 41,634,690 | 454,400 | 73,757 | 99,482,635,492,344 |

On the mixed snapshots, using physical statistics reduced the number
of reversals on all three corpora. After compaction the largest absolute
ticket score difference was 0.01633.

### Why a native merge changes ticket rankings

For the tickets, Tallyho kept the same live scores across compaction.
The number of strict reversals against Tantivy rose from 86 to 500,656.
All 500,656 came from queries containing `body:timeout`.

For example, consider the body term alone. Tallyho ranked `d00000007`
(2.684128) ahead of `d00000314` (2.682227). Tantivy gave them 2.669169
and 2.673550 respectively, reversing their order. Both were below the
top 20. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-09.json) include the shared top IDs
in `canonical_ids` and a `witness` pair for every query with reversals.

The compacted native index recorded **5,468,034** body tokens for
99,800 tickets. Counting the input tokens after the same changes gives
**5,569,941**. During a merge, [Tantivy 0.26.2](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/indexer/merger.rs#L29-L57)
estimates the total for a segment with deletions by summing decoded
field norms of surviving rows. Some lengths above 40 round down.
All three original segments had deletions. The new segments contributed
19,900 tokens without rounding. The resulting average body length was
54.790 instead of 55.811. Titles were short enough to preserve their
exact total.

To isolate this effect, we recalculated [native BM25](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/query/bm25.rs#L96-L129)
in single precision using the compacted total and rounded per-document
lengths. This reproduced the 500,656 reversals, the maximum absolute
score differences and the four canonical top-20 pages for the title
term, body term, cross-field OR and combined query. Changing only the
body total in that calculation to the exact count left 36 reversals,
all in the cross-field OR. Both timed engines used their own totals.

## Platform checks

The final engine source, `3a56897`, passed `blood check` and
`blood lint` (22 advisories), 2,218 workspace tests including
523 cached results, and 1,509 optimized engine and benchmark tests.
The Linux integration suite passed. The static CLI measured
5,660,752 bytes on x86-64 and 4,674,304 bytes on ARM64. Neither
output had Nix store references. See [build targets](../compatibility.md#build-targets)
for the commands and compiler requirements.

We tested migration, recovery and reading, writing and compacting
mapped columns in both directions with 0.8. The [cross-platform
tests](../../tests/cross_platform.py) ran with native x86-64 and ARM64
under QEMU. A [500-round stress run](../stress.md) completed 12,000
batches, 8,000 concurrent reads and 501 compactions. At generation
12,502 all 1,060 live rows matched the replay. The macOS checks
evaluated build settings only. Neither Darwin target was linked
against the Apple SDK or run on macOS.

## Reproduce

1. Follow [the native comparison guide](../../tests/native-tantivy/README.md#check-every-matching-score)
   at `26232d7`. Set `replay=1`, with `fixture=multi size=100000`,
   then `fixture=ordered` at sizes 2000000 and 10000000. The latter
   appears as `large` in the data. Use new private copies for each run.
2. Keep the drivers at `26232d7`. Select the 0.8 library with
   `checkout=/absolute/path/to/0.8`. The baseline uses `f6f1b88`,
   which adds a benchmark timer to `d68ba55` without changing the engine.
   After the timed revision, `4e8f032` added [read-ahead hints](cold-09.md)
   for broad phrases, suggestions and spelling. `380add5` extended
   directory prefetch to 256 paged segments and `3a56897` budgeted
   prefetch by file size. All three builds reproduced the earlier
   counts, ordered IDs and scores for all 207 queries in both Tallyho
   collectors.
3. For the isolated trials use the single batches under
   `isolated_replacement` and `isolated_deletion` in the data, on
   separate copies. Run [persistent reads](../benchmark.md) on each.
   The changed ordered workloads time the first four queries; all
   eight still participate in the score checks.
4. For the one-query write control, use `queries[:1]` in place of
   `queries[:4]` when preparing the 10M requests. In the Python loop
   that computes expected counts, change `range(7 if n == 100000 else 4)`
   to `range(1)` so it checks only `mask-00`. Keep all eight masks
   for the batch generator and score audits. Time the `mixed` phase,
   with all 100 batches and `compact` set to `false`. Start each run
   on a clean copy. Use all six permutations of the three engines in
   `write_repetitions.order`. For `mixed_reverse`, restore all four
   probes and their count checks, then reverse the main 10M order.
5. Use the static musl releases from [bench.nix](../../bench.nix)
   (Blood 0.0.23, generic CPU, `--opt 3`, LTO off) and Cargo release
   (Rust 1.97.1). The trials ran on CPU 5 of a shared Intel Core Ultra 7
   356H, Linux 7.3.8, Btrfs, with a 6,471,680 KiB address-space limit.
   Read each index through before starting each timed process. For
   absent file pages, see [cold reads](cold-09.md).

The shared cgroup recorded 88 pages swapped in and 1,111 swapped out across these measurements.
Its longest full memory stall fraction was 1.356% of a process interval.
These counters include other jobs. The JSON records the executable and
input hashes, execution order, per-commit latencies and audit results.

### Repeat a single change

In the [native comparison block](../../tests/native-tantivy/README.md#check-every-matching-score),
set `replay=1` and insert this example just after the clean audit,
before the first update. Point `data` at an absolute path to the
[0.9 measurements](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-09.json). `jq` selects the identical
batch and queries from that file. GNU `cp` leaves the clean indexes
available for the rest of the block.

```bash
case "$size" in
  100000) key=multi ;;
  2000000) key=ordered ;;
  10000000) key=large ;;
  *) exit 2 ;;
esac
for change in isolated_replacement isolated_deletion; do
  dir=$work/$change
  mkdir "$dir"
  cp -a --reflink=auto "$work/th" "$work/tv" "$dir/"
  jq -c --arg key "$key" --arg change "$change" '
    .fixtures[$key] as $f |
    {queries: [$f.probes[] as $p | $f.queries[$p]],
     batches: [$f[$change]], compact: false}
  ' "$data" > "$dir/update"
  "$updates" "$dir/th" < "$dir/update" > "$dir/th.json"
  native-tantivy updates "$dir/tv" < "$dir/update" > "$dir/tv.json"
  jq -c --arg key "$key" '
    .fixtures[$key] as $f |
    {queries: [$f.probes[] as $p | $f.queries[$p]],
     repeats: $f.fixed_snapshots.clean.repeats}
  ' "$data" > "$dir/read"
  "$bench/bin/bench-static" --json "$dir/th" < "$dir/read"
  native-tantivy "${prefix}read" "$dir/tv" < "$dir/read"
done
```

To compare all scores as well, insert this second block **inside**
the `for change` loop, just before `done`. It uses all the original
queries and checks the edited copies at `$dir/th` and `$dir/tv`.
The replacement leaves the membership masks intact. The deletion
clears byte 50,001 (zero-based) in each mask and in the live ID list.
Both drivers need `original_documents` and `live_ids` together.

```bash
cp "$work"/mask-* "$dir/"
head -c "$size" /dev/zero | tr '\000' '\001' > "$dir/live"
if [ "$change" = isolated_deletion ]; then
  for mask in "$dir/live" "$dir"/mask-*; do
    printf '\000' | dd of="$mask" bs=1 seek=50001 conv=notrunc status=none
  done
fi
for mode in live physical; do
  jq -c --argjson n "$size" --arg path "$dir/live" --arg mode "$mode" '
    . + {original_documents: $n, live_ids: $path} |
    if $mode == "physical" then .queries[].tantivy_stats = true else . end
  ' "$work/queries" > "$dir/$mode.req"
  "$ranked" "$dir/th" "$dir/$mode.req" "$dir"/mask-* > "$dir/scores"
  sha256sum "$dir/scores" >&2
  native-tantivy audit "$dir/tv" "$dir/scores" < "$dir/$mode.req"
  rm "$dir/scores"
done
```
