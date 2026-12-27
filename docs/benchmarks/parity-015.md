# Tallyho 0.15 and Tantivy: search time and ranking agreement

For the 33 most relevant hits on a frequent term after 100 commits to
the 10M index, Tallyho's warm top-only time fell from **23.068 to
3.411 ms**. Tantivy took **0.740 ms**. Tallyho reached **0.202 ms**
when the caller allowed reuse of a validated summary on immutable
files. That choice can delay detection of damaged postings.

On the [limit-20 workload](#the-full-workload), ordinary Tallyho
had lower warm medians than Tantivy for **30/30 counted** and
**29/30 top-only** queries on the host. The earlier host series
under heavier load gave **28/30** for each. In the [offline VM](#one-worker-against-tantivy)
with Blood 0.0.25 the counts were **27/30** and **28/30**.
Opening a reader and answering its [first query](#first-use) can
reverse a warm result.

[Times and requests](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json) · [Complete rankings](#complete-rankings) ·
[Score fingerprints](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-015.json) · [Reproduce](#reproduce)

## What the timers cover

The [Blood driver](../../bench/main.blood) measures planning, scoring
and returning IDs. Counted search returns the exact total and the
page. Top-only returns the page. The [native Rust driver](../../tests/native-tantivy/src/main.rs)
times Tantivy 0.26.2's collectors. It prepares the query outside the
timer and resolves stored IDs after timing each collector. This
lookup can warm the reader for the next measurement. The timing
comparison uses ordinary `f64` Tallyho scoring, live statistics and
the lengths in the [requests](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json). First-page ties and
score rounding can differ from Tantivy. The [complete ranking check](#complete-rankings)
uses separate settings.

Each process opened its own reader. Each collector made an initial
call for each query, then repeated the call for the warm samples.
Only the first query's first collector saw a fresh reader. Page cache
contents could already be warm. The tables give the **median of
process medians in milliseconds**, excluding the initial calls and
one warm-up process per mode per snapshot and block. Each counted
run had to match the expected total. We checked ordered page hashes
including scores across all Tallyho runs. For alternate counted APIs the Tallyho
benchmark also checks the ordinary result after timing all queries.

We checked the native pages separately. For each of 50 combinations
of snapshot and query, each Tantivy collector returned the same IDs
and scores across runs on the host and in the VM. The two collectors
also returned identical ordered IDs to each other. Their scores
differed on three pages: the common OR on clean 2M, clean 10M and
updated 10M. The [ranking audit](#complete-rankings) gives an example.

The host used Blood 0.0.23, a generic static build and the same
Tantivy binary in both series. We ran `comp15` during competing
work, then `repeat15` with the benchmark blocks separated and less
competition. The host tables below use `repeat15` unless specified. The
offline VM used the pinned Blood 0.0.25 compiler and its own 0.14
control. Its [separate comparison](#blood-0025-in-the-offline-vm)
also used the same Tantivy executable. All CPUs were shared.
See [validation](validation-015.md) for build identities and platform
checks.

| Series | Host load at block starts | Measured processes | Major faults | Input blocks | Collector rows |
| --- | --- | ---: | ---: | ---: | ---: |
| `comp15` | 18.09 / 15.52 / 13.23 / 15.90 | 416 | 8 | 1,784 | 6,096 |
| `repeat15` | 6.46 / 7.07 / 8.59 / 9.48 | 416 | 18 | 72,200 | 6,096 |
| `vm15` | — | 160 | 57,082 | 0 | 2,832 |
| `peer15` | — | 236 | 119,046 | 0 | 3,828 |

Host load is the one-minute average before the full, deep, top-first
and pool blocks, in order, on 16 logical CPUs.

Major faults and input blocks cover measured processes, including
open and output. A collector row is one query with one API, including
the warm-up processes. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json) keep the process
medians, summarized tails, first calls, CPU and fault counters.
They also record reader open time in the later series. Whole-process
CPU includes validation and output, so a call to `search_parallel`
can finish sooner without reducing total CPU.

Of the 72,200 input blocks in `repeat15`, 69,880 came from one
0.14 process on updated 10M. It also took 13 major faults. We kept
that sample. The separate eight-round 10M deep-page block had no
major faults.

## Deep pages

For a single term, a [summary](../impact.md) stores up to 32 rows
per term frequency, chosen by shortest field length and then row ID.
Once earlier ID ranges have filled the heap, the score of its worst
hit sets a floor. A later group's best omitted score can fall below
that floor **or tie it**: on a tie, the earlier ID wins. When this
argument or the local retained rows prove the cutoff for every
group, Tallyho can use the summary even for `k > 32`. Otherwise it
reads the primary list. Here `k` is offset plus limit. For these
measurements the offset is zero.

`body:w0`, **counted / top-only**, one worker on host CPU 1. Each
cell combines eight processes with five warm calls per collector in
each process. The counted call ran first. Every reader saw increasing
limits starting at 20, so deeper measurements can reuse earlier work.
On updated 10M the term matched 9,683,707 documents.

| Snapshot | k | 0.14 | 0.15 | 0.15 cached | Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2M clean | 33 | 3.735 / 3.739 | 0.431 / 0.339 | 0.117 / 0.107 | 4.181 / 0.389 |
| 2M clean | 1,000 | 4.804 / 4.785 | 2.015 / 1.983 | 1.692 / 1.698 | 5.785 / 3.741 |
| 2M updated | 33 | 4.123 / 4.093 | 0.410 / 0.377 | 0.168 / 0.140 | 4.799 / 0.457 |
| 2M updated | 1,000 | 5.114 / 5.113 | 2.074 / 2.121 | 1.822 / 1.824 | 6.365 / 3.847 |
| 10M clean | 20 | 0.092 / 0.083 | 0.091 / 0.083 | 0.088 / 0.083 | 20.479 / 0.509 |
| 10M clean | 32 | 0.088 / 0.084 | 0.092 / 0.084 | 0.090 / 0.084 | 20.461 / 0.647 |
| 10M clean | 33 | 20.121 / 20.351 | 3.278 / 3.128 | 0.184 / 0.168 | 20.609 / 0.654 |
| 10M clean | 100 | 20.331 / 20.464 | 3.213 / 3.279 | 0.253 / 0.240 | 20.607 / 1.209 |
| 10M clean | 256 | 20.735 / 20.768 | 3.582 / 3.547 | 0.529 / 0.520 | 21.373 / 2.267 |
| 10M clean | 1,000 | 21.726 / 21.659 | 5.072 / 5.069 | 2.007 / 2.020 | 22.579 / 5.994 |
| 10M updated | 20 | 3.404 / 3.199 | 3.331 / 3.354 | 0.123 / 0.098 | 24.844 / 0.589 |
| 10M updated | 32 | 3.652 / 3.552 | 3.255 / 3.196 | 0.120 / 0.097 | 24.309 / 0.729 |
| 10M updated | 33 | 22.800 / 23.068 | 3.402 / 3.411 | 0.229 / 0.202 | 24.286 / 0.740 |
| 10M updated | 100 | 22.978 / 22.962 | 3.676 / 3.452 | 0.317 / 0.285 | 24.455 / 1.296 |
| 10M updated | 256 | 23.107 / 23.066 | 3.659 / 3.629 | 0.607 / 0.585 | 25.024 / 2.511 |
| 10M updated | 1,000 | 24.017 / 24.268 | 5.256 / 5.371 | 2.221 / 2.246 | 26.196 / 6.340 |

In the earlier `comp15` deep-page block, the top-only time at 33
on updated 10M fell from 24.422 to 4.084 ms. The cached call took
0.209 ms and Tantivy took 0.765 ms. In both runs the default path
still trailed Tantivy at 33, 100 and 256, and led at 1,000. The
work at 20 was already small on the clean index. On the updated
index the 0.15 ordinary top 20 regressed in this block (3.199 to
3.354 ms) and improved in the full workload (2.924 to 2.844 ms).

**Choose the integrity policy explicitly.** On an edited snapshot,
the ordinary APIs verify the primary posting list's checksum even
on a summary hit. They do so on deep pages of clean maps too. An
eligible shallow search on a fully live index can use just the
summary. The opt-in `search_cached_impacts` and `top_k_cached_impacts`
can reuse a validated live frequency on an immutable map. A change
of visibility invalidates that information. A successful reuse can
defer detection of damage to skipped primary bytes until primary
access or `verify`. These calls still check the summary's CRC and
check the primary CRC on fallback.

A [regression test](../../tallyho/ordered_hints_tests.blood) warms
a shallow page, then asks for the 33rd hit with the first range
still unable to prove the cutoff. With a damaged summary checksum
and intact primary, the initial implementation could return the
right hit and overlook the damage. We reproduced the failure, then
[fixed that path](../../tallyho/impact.blood) and checked both APIs.
`comp15` predates the fix. The later timings include it.

### Primary list checks

| Snapshot | Base bytes | Before | After | Ordinary top 33 | Cached top 33 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2M clean | 10,302,579 | 0.234 | 0.222 | 0.351 | 0.113 |
| 2M updated | 10,302,579 | 0.254 | 0.227 | 0.430 | 0.143 |
| 10M clean | 51,525,421 | 2.503 | 2.507 | 2.842 | 0.271 |
| 10M updated | 51,525,421 | 2.630 | 2.776 | 3.013 | 0.281 |

We isolated the cost of checking the primary lists by calling
[`list_bytes`](../../tallyho/index.blood) once per base for `body:w0`
in ascending ID-range order. This includes bounds checks, read-ahead
handling, CRC32 and a format check. It excludes dictionary lookup,
edit tails, scoring and returning IDs. On updated 10M, checking
51.5 MB took 2.630 to 2.776 ms in the two sets of passes. That alone
exceeds Tantivy's top-33 time. Traversal order
and cache behavior can change, so subtracting it from a search
time would give an unreliable estimate of scoring cost.

To repeat this control in a disposable copy, add a helper inside
`namespace tallyho` that gathers `TermInfo` with `lookup_terms`
and `term_info` for `index.segments[ordered_slot(index, i)]` for
each `i` in `0..ordered_size(index)`. Require exactly one ordinal
per base, a nonzero segment start and version 2 or later. Sum
`info.length` outside the timer. Inside the timer, visit the same
slots, call `list_bytes(seg, info)?` and require that exact length.
Time two warm-up passes, discard them, then take 17 passes before
and 17 after the following searches. For limits 20, 33, 100 and
1,000 in order, get one reference top page from each API. Then
alternate which API goes first over 16 timed pairs per limit,
checking every ID and score bit after stopping the clock. Take
six fresh processes per snapshot on host CPU 1 with one worker;
reverse clean and updated order on alternate rounds.

### First use

`body:w0`, limit 20 on a fresh reader, excluding open. Warm cached
uses the same process after its initial call. The top-first block
uses six processes per mode and has no native arm. The counted-first
block uses eight.

| Snapshot | First API | 0.14 | 0.15 | 0.15 cached | Warm cached | Tantivy |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2M updated | Counted | 3.248 | 3.157 | 3.189 | 0.062 | 5.758 |
| 2M updated | Top-only | 3.352 | 3.282 | 3.344 | 0.048 | — |
| 10M updated | Counted | 17.517 | 16.802 | 16.666 | 0.123 | 25.285 |
| 10M updated | Top-only | 17.531 | 16.825 | 17.171 | 0.108 | — |

On updated 10M, open plus first counted query took **51.601, 50.947, 50.651, 29.312 ms**
for 0.14, 0.15, 0.15 cached and Tantivy respectively. We summed
the two measurements within each process before taking medians.
This excludes process startup and JSON parsing.

The cached calls need a validated count. On the updated 10M index
the first top-only call still took 17.171 ms. Reuse helps when an
application keeps the reader open across queries.

## Counted disjunctions

The [parallel API](../execution.md#parallel-counted-or) resolves
frequencies serially so that every partition uses the same global
weights. It can split a broad OR over disjoint base ranges. Each
worker retains its local best `k`, then the caller merges those
hits using the full order, including ID. A row outside a local top
`k` already has at least `k` better rows in that partition. These
measurements change only counted search. The top-only API stays
serial.

`body:w0 OR w1 OR w2 OR w3` in the same field, limit 20 and exact
total. All three modes used six workers on CPUs 0–5, six processes
each and five warm calls per query. Faster means a lower process
median than 0.15 serial in that round. Each process p95 here is the
slowest of five calls. The table gives the median of those maxima.

| Snapshot | 0.14 | 0.15 serial | 0.15 parallel | Parallel faster | Parallel warm p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2M clean | 8.751 | 9.312 | 3.818 | 6/6 | 4.586 |
| 2M updated | 9.493 | 9.313 | 4.997 | 6/6 | 5.837 |
| 10M clean | 43.936 | 43.132 | 16.432 | 6/6 | 20.831 |
| 10M updated | 46.239 | 46.346 | 23.818 | 6/6 | 26.102 |

On updated 10M the four terms matched 9,984,861 documents. The pool
cut the median from 46.346 to 23.818 ms. Median CPU time for the
**whole** process rose from 705 to 801 ms, including the serial
reference check after timing. Under heavier load, the same counted
query took 67.425 ms serially and 45.437 ms with the pool.

## The full workload

One worker, host CPU 1. All 30 ordinary comparisons use a limit of
20 and the serial APIs. Each cell gives **counted / top-only** from
six processes. Each process ran 101 warm calls per collector for
100K tickets, 11 for 2M and five for 10M. The count ran first.
The ordered corpora also included the five deeper limits after
the four ordinary queries; see [deep pages](#deep-pages) for the
separate eight-process comparison. The [requests](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json)
give the exact fields, clauses and filters.

| Snapshot | Query | 0.14 | 0.15 | Tantivy |
| --- | --- | ---: | ---: | ---: |
| Tickets clean | Title | 0.0372 / 0.0371 | 0.0102 / 0.0100 | 0.0435 / 0.0344 |
| Tickets clean | Body | 0.0294 / 0.0297 | 0.0174 / 0.0175 | 0.0364 / 0.0250 |
| Tickets clean | Phrase | 0.5044 / 0.5011 | 0.4997 / 0.4952 | 1.0230 / 1.0201 |
| Tickets clean | Two fields | 0.1403 / 0.1366 | 0.1374 / 0.1335 | 0.1391 / 0.2144 |
| Tickets clean | Tags | 0.0191 / 0.0194 | 0.0195 / 0.0195 | 0.2438 / 0.2320 |
| Tickets clean | Range | 0.0089 / 0.0090 | 0.0089 / 0.0090 | 0.2577 / 0.2339 |
| Tickets clean | Filtered OR | 0.1122 / 0.1127 | 0.1097 / 0.1089 | 0.3341 / 0.3327 |
| Tickets updated | Title | 0.1047 / 0.0999 | 0.0616 / 0.0564 | 0.0997 / 0.0831 |
| Tickets updated | Body | 0.0949 / 0.0944 | 0.0672 / 0.0686 | 0.0955 / 0.0798 |
| Tickets updated | Phrase | 1.0665 / 1.0649 | 1.0058 / 1.0067 | 1.1761 / 1.1742 |
| Tickets updated | Two fields | 0.2393 / 0.2341 | 0.2198 / 0.2133 | 0.3217 / 0.3482 |
| Tickets updated | Tags | 0.0326 / 0.0329 | 0.0329 / 0.0334 | 0.3575 / 0.3361 |
| Tickets updated | Range | 0.0233 / 0.0234 | 0.0241 / 0.0238 | 0.3107 / 0.2748 |
| Tickets updated | Filtered OR | 0.2245 / 0.2223 | 0.2064 / 0.2036 | 0.6890 / 0.6833 |
| 2M clean | Rare | 0.0214 / 0.0208 | 0.0191 / 0.0186 | 0.0564 / 0.0491 |
| 2M clean | Common | 0.0181 / 0.0184 | 0.0190 / 0.0187 | 4.2889 / 0.2755 |
| 2M clean | Sparse OR | 0.3407 / 0.3401 | 0.2179 / 0.3387 | 0.2936 / 0.5111 |
| 2M clean | Common OR | 8.5027 / 8.5322 | 8.4198 / 8.4233 | 15.5954 / 40.2811 |
| 2M updated | Rare | 0.0678 / 0.0664 | 0.0615 / 0.0607 | 0.1159 / 0.0991 |
| 2M updated | Common | 0.3748 / 0.3268 | 0.3214 / 0.2965 | 4.9083 / 0.3390 |
| 2M updated | Sparse OR | 0.4881 / 0.4788 | 0.3203 / 0.4574 | 0.5401 / 0.6784 |
| 2M updated | Common OR | 9.1460 / 8.9666 | 9.0310 / 8.9691 | 16.4118 / 40.5722 |
| 10M clean | Rare | 0.0863 / 0.0809 | 0.0764 / 0.0701 | 0.3711 / 0.2197 |
| 10M clean | Common | 0.0862 / 0.0788 | 0.0846 / 0.0806 | 20.7138 / 0.5204 |
| 10M clean | Sparse OR | 1.9786 / 2.1519 | 1.2202 / 2.0127 | 1.4194 / 2.5246 |
| 10M clean | Common OR | 43.2157 / 42.8980 | 42.2074 / 42.3311 | 80.2260 / 199.3006 |
| 10M updated | Rare | 0.1422 / 0.1366 | 0.1237 / 0.1174 | 0.4148 / 0.2868 |
| 10M updated | Common | 3.1501 / 2.9238 | 2.9530 / 2.8439 | 23.2085 / 0.5702 |
| 10M updated | Sparse OR | 2.4410 / 2.2855 | 1.4621 / 2.1114 | 1.7249 / 2.6474 |
| 10M updated | Common OR | 43.9984 / 43.7538 | 43.6099 / 43.6406 | 76.4761 / 194.6155 |

Relative to 0.14, 0.15 had lower medians in 25/30 counted and
24/30 top-only comparisons. Some small queries got slower: counted
tags and ranges on both ticket snapshots and the counted common
term on clean 2M. On updated 10M, counted sparse OR improved from
2.441 to 1.462 ms. The top-only sparse OR still uses the windowed
collector. In the higher-load series, Tantivy led on both counted
10M sparse OR queries and the top-only one after updates.

Against Tantivy in `repeat15`, Tallyho had the lower median in
177 of 180 paired counted rounds and 174 of 180 top-only rounds.
All three counted losses were on the two-field OR on clean tickets;
the six top-only losses were on the common term on updated 10M.
These are repeated observations on fixed queries and shared files.
The number of wins does not estimate the odds of winning on a
different workload.

## Blood 0.0.25 in the offline VM

### One worker against Tantivy

In `peer15`, each program ran on guest CPU 1. We used the same
optimized native comparator, dynamic libraries and six native
index directories as on the host. We verified all 1,980 native
index files before and after the replay. Both versions of Tallyho
used Blood 0.0.25. We kept the host query order, repeat counts
and process rotations for the full and deep-page blocks.

Here is how often ordinary 0.15 took less time than Tantivy
at limit 20. Both clean and updated snapshots count. Each median
summarizes six process medians. Pairs compare corresponding rounds.

| Collection | Counted medians | Counted pairs | Top-only medians | Top-only pairs |
| --- | ---: | ---: | ---: | ---: |
| 100K tickets | 13/14 | 78/84 | 14/14 | 84/84 |
| 2M | 8/8 | 48/48 | 7/8 | 45/48 |
| 10M | 6/8 | 38/48 | 7/8 | 40/48 |
| All | 27/30 | 164/180 | 28/30 | 169/180 |

Tantivy led on the counted two-field OR on clean tickets and
the counted sparse OR on both 10M snapshots. For top-only it
led on the common term after updates at both 2M and 10M. Against
0.14, the new engine had lower medians in 24 of 30 counted
and 25 of 30 top-only cases.

Selected **counted / top-only** medians in ms. The first four
rows use the full workload. The last four use the separate
eight-round deep-page block.

| Updated 10M | 0.14 | 0.15 | 0.15 cached | Tantivy |
| --- | ---: | ---: | ---: | ---: |
| Rare | 0.1695 / 0.1637 | 0.1513 / 0.1380 | — | 0.4565 / 0.3025 |
| Common | 4.6194 / 4.7070 | 4.2838 / 4.0876 | — | 20.9549 / 0.5357 |
| Sparse OR | 2.8389 / 2.8031 | 1.8457 / 2.1782 | — | 1.6378 / 2.4930 |
| Common OR | 52.7428 / 52.8448 | 51.9958 / 51.3173 | — | 71.1681 / 185.8815 |
| Common, k=33 | 22.3152 / 22.4665 | 4.7285 / 4.5518 | 0.2440 / 0.2181 | 21.3336 / 0.6652 |
| Common, k=100 | 22.5968 / 22.5138 | 4.7442 / 4.6841 | 0.3233 / 0.2941 | 21.6082 / 1.2402 |
| Common, k=256 | 22.7731 / 22.8618 | 4.9847 / 4.9506 | 0.6043 / 0.5773 | 21.9066 / 2.3079 |
| Common, k=1000 | 23.8378 / 23.6633 | 6.8579 / 6.5411 | 2.1222 / 2.1244 | 23.2896 / 6.2573 |

On a fresh reader, open plus the first counted common query
at limit 20 in the deep-page block took **113.614, 108.204, 109.913, 75.068 ms**
for 0.14, 0.15, 0.15 cached and Tantivy, respectively. As on the
host, these measurements allow warm OS caches and exclude process
startup. We kept the guest results separate because CPU and file
access differ from the host. The guest recorded 119,046 major
faults and zero input blocks in this series. The fault count
alone cannot tell us how often the host read from disk.

### Six-worker search

In `vm15`, the table shows **counted / top-only** medians
in ms, with six workers in each mode and three warm calls
per collector per process. The 10M series
used eight rounds, the others six. The pool setting affects only
eligible counted OR queries. A cached OR is still an ordinary OR.
This block compares only Tallyho APIs.

| Snapshot | Query | 0.14 | 0.15 | 0.15 cached | 0.15 pool |
| --- | --- | ---: | ---: | ---: | ---: |
| Tickets updated | Phrase | 1.340 / 1.337 | 1.309 / 1.301 | 1.059 / 1.045 | 1.062 / 1.059 |
| Tickets updated | Filtered OR | 0.318 / 0.311 | 0.299 / 0.289 | 0.242 / 0.234 | 0.243 / 0.238 |
| 2M updated | Common OR | 10.450 / 9.909 | 10.633 / 10.169 | 10.517 / 10.221 | 4.845 / 10.617 |
| 10M clean | Common OR | 43.286 / 43.959 | 44.208 / 43.656 | 44.466 / 43.530 | 12.609 / 43.831 |
| 10M updated | Sparse OR | 2.986 / 2.637 | 2.161 / 2.475 | 2.319 / 2.661 | 2.233 / 2.746 |
| 10M updated | Common OR | 53.300 / 52.568 | 54.029 / 53.466 | 54.214 / 53.551 | 21.721 / 54.984 |
| 10M updated | Common | 5.029 / 4.978 | 4.864 / 4.775 | 0.222 / 0.119 | 5.045 / 4.820 |
| 10M updated | Common, k=33 | 22.559 / 22.633 | 4.846 / 4.673 | 0.269 / 0.222 | 5.089 / 5.162 |
| 10M updated | Common, k=1000 | 24.259 / 24.092 | 6.871 / 6.961 | 2.245 / 2.148 | 7.194 / 6.947 |

For the common four-term OR, parallel counted search finished
sooner than serial 0.15 in all 28 paired rounds across the two
ordered corpora. On updated
10M it took 21.721 ms against 54.029 ms. Parallel dispatch
leaves top-only queries on the serial path. Sparse OR stays
serial in both settings; the pool setting had the lower counted
time in only 10 of 28 rounds on that query.

The ordinary APIs had mixed results here. At limit 20, 0.15
had lower medians than 0.14 on 19 of 30 counted and 18 of 30
top-only cases. On clean tickets the counted phrase median rose
from 0.626 to 0.861 ms. Both builds had individual process
medians near 0.62 and 0.87 ms. These six rounds do not identify
the cause. Even within 0.15, where neither optimization applies
to that phrase, its counted median was 0.619 ms in the cached
run and 0.867 ms in the pool run.

## Complete rankings

All **230 canonical top-20 ID lists** matched Tantivy, including
20 empty lists. The comparison uses the same ascending-ID tie-break
after scoring every match. Actual top-only pages can choose different
IDs at tied cutoffs. The [0.14 cutoff check](parity-014.md#why-the-top-pages-differed)
illustrates this with the rare term `quasar`.

We compared **five snapshots** per corpus: clean, one replacement,
one deletion, 100 small updates and compaction after the updates.
For the [single-precision comparison](../scoring.md#tantivy-comparisons)
we selected physical statistics, bucketed field lengths and
`tantivy_f32` where supported. The fuzzy prefix probe keeps its
ordinary scoring mode. We ran each query in the original and reversed
clause orders. The native scorer retained its own token totals.

A mismatch means the Tallyho score differs from the native score
widened to `f64`. A reversal requires a pair with a strict preference
in each engine, in opposite directions. A tie in either engine
excludes that pair. Each match count covers one order, summed over
the five snapshots and all queries. A document can match many queries.

| Corpus | Matches | Mismatches, forward | Mismatches, reverse | Reversals, forward | Reversals, reverse |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K tickets | 722,550 | 39,762 | 39,762 | 500,692 | 500,692 |
| 2M | 27,035,891 | 9,164 | 13,885 | 0 | 0 |
| 10M | 135,211,307 | 4,000 | 5,844 | 1 | 0 |

**Tallyho reproduced all 72 score fingerprints from 0.14**, including
the other precision, statistics and length controls. These cover 552
query lists and 782,258,218 matches. The [Blood driver](../../tests/ranked.blood)
checks every ID against independent membership masks and every selected
hit against its exhaustive score. It rejects a better omitted hit or
a wrong tie-break. The ordinary, parallel and cached collectors agreed
on ordered IDs and score bits. The counted APIs also agreed on total
and generation.

### Checking offsets

The timings raise the limit with offset zero. We separately checked
**352 requests with 3,742 hits per mode** against slices of seven
exhaustive score streams on the host. This included the 32nd and
33rd hits, pages ending at 256 and 257, the 5,494th hit, zero limits
and offsets beyond the last match. Every total, returned ID and score
bit agreed with the slice.

We used the updated ticket, 2M and 10M snapshots and also clean and
compacted 2M. For each query listed under `after_crc.offsets` in the
[validation data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-015.json), take the nonnegative values
from the [score stream](../../tests/ranked.blood) in original document
order. Sort by descending score and ascending ID, then take each
`[offset, limit]` slice. Compare both collectors in `--json` with
one warm repetition and six workers: ordinary 0.14, ordinary 0.15,
0.15 with `parallel_exact`, and 0.15 with `cached_exact`,
`cached_impacts` and `top_first`. The 0.15 builds used `e70b5b5`.

### Weighted queries

We also tested repeated clauses with different boosts, missing
leading terms and up to eight clauses on clean and updated tickets
and 2M documents. Limits of 32, 33, 256 and 257 straddle the
impact and parallel cutoffs. Repeated clauses take the union
path even when they name the same term. The 64 additional
lists covered 32,607,520 matches. All collectors agreed with the
exhaustive traversal. The host and 0.0.25 VM produced identical
score streams. These are separate from the 0.14 and native comparisons.

To repeat the check, use `after_crc.weighted.fixtures` in the
[validation data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-015.json). Run the [ranked driver](../../tests/ranked.blood)
from `e70b5b5` with six workers, the supplied `queries` and `repeats: 1`.
Use `mask_indices` to select the original membership file for each
query in order. The extra clauses repeat an existing term or add an
absent one, so each query keeps the same matches. For updated indexes
also supply `original_documents` and `live_ids`. Hash the binary
output of each run, including the counts.

### One reversal in the last scoring window

All score differences at 2M and 10M came from the four-term OR
and were at most two representable `f32` steps. On updated 10M,
**one of 49,838,888,082,275 strict pairs** reversed in forward
order. These two documents matched all four terms. Each score moved
by one step, in opposite directions. Scores below are raw `f32`
bits written as unsigned integers.

| ID | Position in segment (zero-based) | Last window starts | Request order | Native traversal |
| --- | ---: | ---: | ---: | ---: |
| `d09649672` | 399,672 of 400,000 | 397,312 | 1,069,467,824 | 1,069,467,823 |
| `d06449394` | 3,199,394 of 3,200,000 | 3,198,978 | 1,069,467,823 | 1,069,467,824 |

Tallyho adds `w0`, `w1`, `w2`, `w3` in request order. Tantivy's
[buffered union](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/query/union/buffered_union.rs#L9-L80)
processes windows of 4,096 document positions. When a scorer runs out,
the last remaining scorer moves into its slot. All four ended in the
last window of each of these segments. The
[sum](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/query/score_combiner.rs#L38-L54)
therefore saw `w0`, `w3`, `w2`, `w1` for these hits.

We advanced a fresh Boolean scorer to each document, replayed the
windows with four independent term scorers, and compared the two
sums with the actual scores. The four contributions matched the
individual seeks in the native audit. Rounding after each addition
in the two orders reproduces all four numbers. See `last_window` in
the [ranking data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-015.json) for the inputs. The earlier
[0.14 audit](parity-014.md#complete-rankings) found zero reversals
on this corpus. Its Tallyho scores are identical. We did not retain
the earlier native segment layout, so we cannot identify the precise
change that moved this pair into the final windows.

Ties can change more often. On 10M the native scorer alone tied
936 pairs forward and 1,226 in reverse. Even within Tantivy, a
top-only collector can return different score bits from a counted
collector. For example, on the same updated OR, `d07802612` scored
`1074530942` counted and `1074530941` top-only. The audit uses
the full scorer traversal for ranking and checks both actual pages
separately.

### Compacted tickets

Every ticket difference came from the compacted snapshot. After
the updates, the 99,800 live tickets contained **5,569,941 body
tokens**. Tantivy reported **5,468,034** after merging. Its title
count of 517,259 was exact. This matters because average field
length affects the relative contribution of each field.

We repeated the native audit on all three compacted collections in
both orders with `token_totals` from the generated documents. On
tickets, setting `{"body":5569941,"title":517259}` raised score
agreement from 105,378 to **all 145,140 matches** and removed all
500,692 reversals in each order. Only the diagnostic statistics
provider changed. Tallyho retains exact totals. The main table keeps
the native result so that the effect of different statistics stays
visible.

## Reproduce

Use the [validated revisions and compilers](validation-015.md#which-code-ran).
Build each revision's own `bench/` and use the 0.15
[ranked driver](../../tests/ranked.blood) with the 0.15 library.
Build the [native comparator](../../tests/native-tantivy/README.md)
with the checked-in lockfile in release mode. The comparison used
Tantivy 0.26.2. The two timing series on the host used Blood 0.0.23;
the Linux VM used Blood 0.0.25. We left OS caches in place.

1. Generate the three corpora and membership masks with the
   [fixture recipe](performance-013.md#reproduce). Use the 0.14
   `bench-static --stream` and native `multi-stream` (tickets) or
   `stream` (ordered documents). Copy the clean indexes before
   [applying the updates](../../tests/native-tantivy/README.md#replay-replacements-and-deletes).
   For the single replacement and deletion, use the isolated batches
   from `fixtures` in [the earlier data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-09.json) on
   separate clean copies. Compact copies of the fully updated indexes.
   Check Tallyho's `CURRENT` hashes. Native segment IDs and grouping
   can vary between builds. We recorded the sizes and delete counts
   in [the ranking data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-015.json).
2. Pick the query list and repeat count from [the timing data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json).
   In the example below, `index` is the updated 10M Tallyho directory,
   `tv` is its Tantivy counterpart and `old` and `new` name the two
   static Blood benchmarks. Run from the repository root in Bash,
   with `native-tantivy` on `PATH`. Each command opens its own reader.

```bash
set -euo pipefail
export BLOOD_THREADS=1
request() {
  git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/parity-015.json |
    jq -cj '
    .fixtures.large as $q |
    .series.repeat15.blocks.deep.results["large-up"] |
    {queries: [.queries[] as $name | $q[$name]], repeats}
  '
}
request | taskset -c 1 "$old" --json "$index"
request | taskset -c 1 "$new" --json "$index"
request | jq -cj '.cached_impacts=true | .cached_exact=true' |
  taskset -c 1 "$new" --json "$index"
request | taskset -c 1 native-tantivy read "$tv"
```

3. Use `multi-read` for tickets. Run one excluded warm-up process
   per mode per snapshot and block. For three modes, run the six
   permutations in lexicographic order of their positions in `modes`.
   For four, rotate one place to the left each round and reverse the
   order starting with round five. The host and the one-worker VM
   runs warm up in `modes` order.
   In the top-first block set `top_first=true` on each request. In
   the pool block use CPUs 0–5 and `BLOOD_THREADS=6` for all three
   builds. Set `parallel_exact=true` only on the parallel run. Its
   top-only calls stay serial. In the VM use guest CPU 1 for the
   one-worker full and deep-page comparisons. For the separate `vm`
   block use six workers without pinning. Warm up in the order cached, new,
   old, parallel. Run the four-mode rotation for eight rounds on 10M
   and only six on the other collections. Those six rounds do not
   balance every position. Keep all measured samples. Check totals
   everywhere. Compare ordered hits and scores across Tallyho builds.
   For each native collector, check `hits` against that collector's
   previous runs on the same physical index. Compare the ordered IDs
   between the two native collectors and report any score differences.
4. For complete rankings, use the [full score example](../../tests/native-tantivy/README.md#check-every-matching-score)
   and the [scoring controls](performance-012.md#reproduce). Use the
   exact query order in `ranking-015.json`, reverse the clause arrays
   for the second order, and keep the membership files in query
   order. Set `BLOOD_THREADS=6`. Compare the count and hash of each
   of the 72 streams with `parity-014.json`. Feed the 30 `f32` and
   `reverse` requests and corresponding score streams to
   `native-tantivy audit`. For the six additional comparisons on
   compacted data, supply `token_totals` on the native side alone.
5. To check the reversal arithmetic independently, fold each row of
   `last_window.pair` in both orders. This example uses only the
   four recorded single-term scores per document:

```python
import json
import struct
import subprocess

def f32(bits):
    return struct.unpack("<f", struct.pack("<I", bits))[0]

def bits(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]

data = json.loads(subprocess.check_output([
    "git", "show", "507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/ranking-015.json"
]))
for row in data["last_window"]["pair"]:
    for order, expected in [(range(4), "request_bits"), (row["order"], "traversal_bits")]:
        score = 0.0
        for i in order:
            score = f32(bits(score + f32(row["contributions"][i])))
        assert bits(score) == row[expected]
```

To check the traversal on a new native index, look up each witness
by stored ID. Advance a Boolean scorer to its physical address in
that segment. With individual scorers, start each window at the
minimum remaining position and advance each scorer to at least
`start + 4096`. On exhaustion swap in the last scorer and process
it at the same slot. Compare the sum in the observed order against
the Boolean score. Different segment layouts can produce different
witnesses or none.
