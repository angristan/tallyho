# Tallyho 0.16 and Tantivy: opening, search and ranking

**The largest gains came on the first search after edits.** On
10 million documents after 100 small updates, opening a reader
and counting 9,683,707 matches while returning the best 33 took
**58.21 → 29.98 ms** on the Linux host. Enabling parallel opening
and search with eight workers brought that to **20.06 ms**. In the
offline Linux VM with the pinned Blood 0.0.25, the same three
medians were **114.14 → 90.34 → 69.59 ms**.

On a warm reader the choice of collector matters. Tallyho was
usually faster than Tantivy when we asked for an exact count and
20 hits. Tantivy was still faster at returning 33 hits for this
common term without a count. Tallyho's [cached collectors](../search/impact.md#reusing-a-validated-summary)
can reverse that result if the application can guarantee file
integrity between reads.

The [timers](#what-the-timers-cover) exclude process startup. All
indexes were local and synthetic. We used the same files on both
systems. For relevance on real queries see the [public study](public-016.md).

[Measurements by round](parity-016.json) ·
[Reader allocations](#reader-allocations) ·
[Complete rankings](#complete-rankings) ·
[Reproduce](#reproduce)

## First search on a new reader

We asked for the first 33 hits for `w0`. This is the first page size
past the 32-hit impact summary. The reader needs to check large
primary posting lists. Each cell gives **open + first search in ms**.
`Serial`, `4`, `8` and `Cached` are 0.16. Numbers denote the worker
pool size for parallel opening and search. `Count` includes the exact
total; `Top` asks only for the hits. Tantivy's driver always counts
first, so we have no comparable top-first sample for it.

The last two columns give the median change from 0.15 within a round
and the number of rounds that were faster. The other columns give
medians for each version, so subtracting them can give a different
answer.

| System | Index | First | 0.15 | Serial | 4 | 8 | Cached | Tantivy | 4 vs 0.15 | 8 vs 0.15 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Host | 2M | Count | 5.32 | 5.29 | 4.96 | 4.69 | 5.35 | 5.87 | -0.24 (6/12) | -0.67 (11/12) |
| Host | 2M | Top | 5.28 | 5.12 | 6.10 | 6.58 | 5.43 | — | +0.88 (0/10) | +1.21 (0/10) |
| Host | 2M edited | Count | 12.94 | 7.27 | 7.30 | 6.92 | 7.25 | 12.03 | -5.82 (11/12) | -6.38 (12/12) |
| Host | 2M edited | Top | 12.70 | 6.95 | 6.30 | 7.34 | 7.02 | — | -6.44 (10/10) | -5.99 (10/10) |
| Host | 10M | Count | 26.10 | 26.31 | 18.49 | 16.92 | 26.22 | 25.93 | -8.26 (10/12) | -8.49 (10/12) |
| Host | 10M | Top | 26.09 | 26.01 | 25.60 | 25.96 | 26.19 | — | -0.52 (9/10) | -0.12 (6/10) |
| Host | 10M edited | Count | 58.21 | 29.98 | 21.22 | 20.06 | 29.64 | 36.02 | -37.18 (12/12) | -38.62 (12/12) |
| Host | 10M edited | Top | 59.39 | 29.79 | 20.90 | 20.76 | 29.92 | — | -37.34 (10/10) | -37.57 (10/10) |
| VM | 2M | Count | 18.09 | 17.32 | 14.93 | 15.55 | 17.39 | 13.26 | -2.77 (12/12) | -2.07 (12/12) |
| VM | 2M | Top | 18.51 | 18.09 | 19.32 | 19.99 | 18.69 | — | +0.97 (2/10) | +1.84 (1/10) |
| VM | 2M edited | Count | 27.72 | 21.00 | 17.80 | 17.75 | 21.75 | 54.54 | -8.92 (12/12) | -8.97 (12/12) |
| VM | 2M edited | Top | 25.39 | 19.88 | 18.06 | 17.48 | 21.15 | — | -6.39 (10/10) | -7.62 (10/10) |
| VM | 10M | Count | 82.83 | 81.91 | 64.25 | 64.83 | 82.68 | 34.94 | -20.55 (12/12) | -18.02 (12/12) |
| VM | 10M | Top | 84.04 | 86.70 | 76.98 | 81.93 | 80.21 | — | -2.84 (6/10) | -1.17 (5/10) |
| VM | 10M edited | Count | 114.14 | 90.34 | 70.82 | 69.59 | 89.57 | 65.38 | -42.19 (12/12) | -44.11 (12/12) |
| VM | 10M edited | Top | 114.29 | 87.51 | 65.35 | 71.68 | 78.94 | — | -47.27 (10/10) | -43.10 (10/10) |

**Opening accounts for most of the serial improvement.** In the
edited 10M counted runs, opening alone fell from 37.04 to 10.17 ms
on the host and from 64.48 to 40.99 ms in the VM. The first search
itself went from 21.67 to 19.82 ms on the host and from 47.19 to
49.26 ms in the VM. The reader now uses the hidden-row bitmap
directly and usually has far fewer [field lengths to add up](#reader-allocations).

Against Tantivy on that same task, eight workers finished sooner
in **12 of 12** host rounds and **6 of 12** VM rounds. In the VM,
the medians above favor Tantivy. The median of the paired differences
favors Tallyho by 2.03 ms. The times overlapped: 59.70–76.92 ms with
eight workers and 62.18–86.87 ms with Tantivy.

**Clean snapshots behave differently.** On clean 2M, requesting
only the hits first with four workers took longer than 0.15 in
all ten host rounds and eight of ten VM rounds. On an all-live
range, [top-only search](../search/execution.md#parallel-counted-or) can
skip positions in blocks that cannot win. Workers wait for prior
position validation before repeating the primary checksum there.
Counting can validate those positions on the first call.

### Does it depend on which ran first?

On edited 10M, we split the paired differences by launch order.
Each cell is a median change from 0.15 in ms: six pairs per order
for counted, five for top-only. A negative value favors 0.16.

| System | First | 0.16 | 0.15 ran earlier | 0.16 ran earlier |
| --- | --- | ---: | ---: | ---: |
| Host | Count | Serial | -28.58 | -28.55 |
| Host | Count | 4 | -37.26 | -35.14 |
| Host | Count | 8 | -40.38 | -34.43 |
| Host | Top | Serial | -29.63 | -28.71 |
| Host | Top | 4 | -38.62 | -37.31 |
| Host | Top | 8 | -37.92 | -37.23 |
| VM | Count | Serial | -26.04 | -17.42 |
| VM | Count | 4 | -39.60 | -42.19 |
| VM | Count | 8 | -42.30 | -48.41 |
| VM | Top | Serial | -28.31 | -22.08 |
| VM | Top | 4 | -46.43 | -51.17 |
| VM | Top | 8 | -40.30 | -43.99 |

Every one of these comparisons favored 0.16 in every round. The
size of the saving varied. For example, with eight workers the
host saved 40.38 ms on the counted request when 0.15 ran earlier
and 34.43 ms when it ran later. We kept both orders in the results.

### Which phase benefits from more workers?

The `width` block isolates the phases on edited 10M. It uses 14
rounds per cell. `Open` splits directory decoding only. `Validate`
uses parallel collectors after a serial open. Both use a four-worker
pool. `1` calls the parallel APIs on a single-worker pool. For this
single term, workers can check postings; the caller ranks the hits.

Times are ms. Open, CPU time, elapsed wall time and peak RSS are
from the counted-first processes. CPU, wall time and RSS cover the
entire process, including both collectors, repetitions and any
reference queries. `Count first` and `Top first` exclude opening.
The sums are medians of the two timers added within each process.

| System | Mode | Open | Count first | Top first | Open + count | Open + top | CPU | Wall | RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Host | Serial | 10.83 | 21.31 | 21.04 | 32.19 | 31.83 | 63.49 | 64.16 | 85.3 |
| Host | 1 | 11.35 | 21.19 | 21.26 | 32.46 | 32.43 | 68.36 | 68.89 | 85.4 |
| Host | 2 | 10.81 | 12.35 | 12.53 | 23.12 | 22.11 | 73.43 | 50.16 | 85.4 |
| Host | 4 | 10.18 | 12.59 | 12.31 | 24.90 | 22.23 | 75.20 | 52.76 | 85.5 |
| Host | 8 | 9.84 | 10.09 | 10.26 | 20.01 | 20.94 | 77.86 | 46.05 | 85.7 |
| Host | Open | 9.94 | 21.35 | 21.07 | 31.48 | 30.95 | 66.85 | 63.47 | 85.5 |
| Host | Validate | 10.74 | 13.23 | 13.11 | 23.88 | 23.90 | 73.08 | 51.06 | 85.4 |
| VM | Serial | 40.59 | 48.38 | 49.00 | 89.32 | 88.74 | 96.26 | 120.23 | 84.6 |
| VM | 1 | 39.60 | 48.06 | 47.57 | 86.74 | 87.84 | 99.48 | 123.88 | 84.7 |
| VM | 2 | 40.59 | 33.76 | 33.03 | 73.06 | 70.54 | 111.19 | 103.65 | 84.8 |
| VM | 4 | 36.72 | 33.47 | 31.91 | 69.71 | 70.44 | 119.00 | 95.99 | 84.7 |
| VM | 8 | 38.28 | 37.28 | 35.90 | 74.99 | 71.88 | 156.48 | 103.66 | 84.8 |
| VM | Open | 39.14 | 47.69 | 46.36 | 86.70 | 85.35 | 99.67 | 119.33 | 84.5 |
| VM | Validate | 40.79 | 31.02 | 30.45 | 73.05 | 67.93 | 124.29 | 103.07 | 84.8 |

Splitting the posting checks alone reduced open + first counted
search in **14 of 14 rounds** on each system. The paired median
saving over 0.16 serial was 8.30 ms on the host and 18.65 ms in
the VM. Splitting only the open saved 1.06 and 4.98 ms, respectively.
For top-only, parallel posting checks saved 7.90 and 18.33 ms,
again in the median pair.

Eight workers beat four on open + count in 13 of 14 host rounds
and only two of 14 VM rounds. In the VM, moving from four to eight
also raised median process CPU time from 119 to 156 ms. Choose the
pool size with the target workload and available CPU in mind.

### Opening and a short first query

These `wide` results use the first title query on tickets and a rare
term on ordered documents. They show **open / open + first counted
search**, in ms. The two numbers in a cell come from the same
processes. `6` uses parallel opening and both parallel collectors.

| System | Index | 0.15 | Serial | 6 | Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Host | 100K | 3.841 / 3.975 | 3.872 / 4.009 | 2.446 / 2.590 | 0.392 / 0.520 |
| Host | 100K edited | 6.514 / 6.962 | 6.451 / 6.936 | 5.508 / 5.936 | 4.987 / 5.328 |
| Host | 2M | 1.674 / 1.972 | 1.619 / 1.924 | 2.102 / 2.425 | 0.525 / 0.980 |
| Host | 2M edited | 8.276 / 8.832 | 3.233 / 3.749 | 3.542 / 4.032 | 5.153 / 5.920 |
| Host | 10M | 7.673 / 9.900 | 7.513 / 9.587 | 5.320 / 7.391 | 0.469 / 2.229 |
| Host | 10M edited | 36.341 / 38.554 | 10.288 / 12.848 | 8.046 / 10.679 | 5.357 / 7.724 |
| VM | 100K | 7.387 / 8.381 | 7.479 / 8.420 | 6.013 / 7.025 | 3.706 / 4.822 |
| VM | 100K edited | 10.527 / 11.814 | 10.866 / 12.175 | 9.878 / 11.398 | 46.129 / 47.751 |
| VM | 2M | 8.314 / 9.128 | 9.798 / 11.179 | 9.865 / 11.134 | 12.489 / 15.457 |
| VM | 2M edited | 16.502 / 17.643 | 12.422 / 13.982 | 13.072 / 14.483 | 52.021 / 55.436 |
| VM | 10M | 41.253 / 46.813 | 47.602 / 54.214 | 36.121 / 41.209 | 18.417 / 24.695 |
| VM | 10M edited | 75.396 / 80.938 | 43.767 / 49.862 | 42.263 / 47.922 | 48.722 / 53.787 |

For the rare term `quasar`, the serial reader beat 0.15 on both
edited ordered indexes in all ten rounds on each system. On edited
10M, the paired median saving through the first page was 25.66 ms
on the host and 30.98 ms in the VM. On edited 2M, using six workers
instead of the new serial reader added 0.29 and 0.50 ms in the
median pair. Even the faster Tallyho opens on clean 10M took longer
than Tantivy's on both systems.

## Warm searches

### Top 20

For each of 30 cases we compared the median warm p50 across ten
processes. Each cell counts **counted / top-only** queries. The cut
at 20 excludes the five larger limits in the ordered workloads.
A win here gives equal weight to saving a microsecond and saving a
millisecond.

| System | Mode | Faster than 0.15 | Faster than Tantivy | Tied with Tantivy |
| --- | ---: | ---: | ---: | ---: |
| Host | 0.15 | — | 27 / 26 | 0 / 0 |
| Host | Serial | 11 / 15 | 27 / 25 | 0 / 0 |
| Host | 6 | 18 / 17 | 27 / 26 | 0 / 0 |
| Host | Cached | 11 / 14 | 27 / 29 | 0 / 0 |
| VM | 0.15 | — | 29 / 29 | 0 / 0 |
| VM | Serial | 8 / 8 | 28 / 26 | 0 / 0 |
| VM | 6 | 11 / 8 | 25 / 24 | 0 / 0 |
| VM | Cached | 13 / 11 | 28 / 29 | 0 / 0 |

Selected edited cases, **counted / top-only in ms**. The first
collector in these processes was counted. See the [query objects](parity-016.json)
for the terms, filters and field settings.

| System | Index | Query | 0.15 | Serial | 6 | Cached | Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Host | 100K edited | title | 0.0995 / 0.0901 | 0.0990 / 0.0895 | 0.0963 / 0.0899 | 0.0983 / 0.0894 | 0.1439 / 0.1209 |
| Host | 100K edited | phrase | 1.0022 / 1.0027 | 0.9905 / 0.9894 | 0.9939 / 0.9904 | 0.9847 / 0.9869 | 1.1318 / 1.1215 |
| Host | 100K edited | filtered | 0.2048 / 0.2036 | 0.1981 / 0.1953 | 0.1993 / 0.1968 | 0.1990 / 0.1959 | 0.6891 / 0.6855 |
| Host | 2M edited | common or | 8.7671 / 8.6559 | 9.2582 / 9.1570 | 2.7175 / 8.4712 | 9.3251 / 9.2722 | 18.1594 / 39.3435 |
| Host | 10M edited | rare | 0.1250 / 0.1195 | 0.2218 / 0.2039 | 0.2142 / 0.2082 | 0.2240 / 0.2093 | 0.9297 / 0.4756 |
| Host | 10M edited | common | 3.3611 / 3.2973 | 3.4069 / 3.2889 | 2.0099 / 1.9020 | 0.1641 / 0.1254 | 22.2165 / 0.5529 |
| Host | 10M edited | rare or | 1.8168 / 2.5821 | 1.8337 / 2.3682 | 3.4015 / 2.6755 | 1.8714 / 2.3799 | 2.1370 / 2.4981 |
| Host | 10M edited | common or | 43.7555 / 44.9747 | 46.0786 / 46.4407 | 14.0541 / 43.4084 | 46.0547 / 46.0435 | 85.1641 / 193.4263 |
| VM | 100K edited | title | 0.0698 / 0.0527 | 0.0730 / 0.0539 | 0.1009 / 0.0904 | 0.0689 / 0.0534 | 0.0994 / 0.0823 |
| VM | 100K edited | phrase | 1.0499 / 1.0470 | 1.0234 / 1.0221 | 1.0295 / 1.0286 | 1.0255 / 1.0223 | 1.1248 / 1.1051 |
| VM | 100K edited | filtered | 0.2309 / 0.2283 | 0.2265 / 0.2243 | 0.2310 / 0.2284 | 0.2273 / 0.2249 | 0.6836 / 0.6756 |
| VM | 2M edited | common or | 9.1738 / 9.1125 | 9.0892 / 8.9786 | 2.6912 / 8.2137 | 9.3000 / 9.1333 | 16.9913 / 38.8340 |
| VM | 10M edited | rare | 0.1482 / 0.1387 | 0.1955 / 0.1834 | 0.1491 / 0.1390 | 0.1389 / 0.1368 | 0.4408 / 0.2960 |
| VM | 10M edited | common | 3.9126 / 3.7600 | 3.8908 / 3.7486 | 1.6671 / 1.3926 | 0.1440 / 0.1121 | 20.9420 / 0.5423 |
| VM | 10M edited | rare or | 1.4799 / 2.0369 | 1.6014 / 2.1851 | 1.6869 / 2.1814 | 1.5464 / 2.2191 | 1.9503 / 2.4270 |
| VM | 10M edited | common or | 50.8029 / 50.5444 | 51.2905 / 51.2364 | 12.9838 / 45.6653 | 51.2254 / 51.0629 | 84.4962 / 192.2238 |

**Warm serial searches often took longer than in 0.15.** On edited
10M the host took 0.125 → 0.222 ms to count and return the first
20 hits for `quasar`. It was slower in nine of ten pairs. In the
VM the medians also rose, but the paired change was under 0.001 ms
and each version won five rounds.

**Counted OR benefits most from workers.** On the edited 10M
four-term OR, six workers saved 29.17 ms on the host and 37.70 ms
in the VM in the median pair against 0.15. Every counted pair
improved. The [counted collector](../search/execution.md#parallel-counted-or)
can split the ranking itself. Top-only keeps a single cutoff and
ranks on the caller. Its paired change was +0.30 ms on the host
and −4.88 ms in the VM. The host's rare OR went the other way:
six workers took longer than 0.15 to count it in all ten rounds.

### More hits for a common term

These `deep` queries reuse a reader and increase the requested page
size in the order shown. They all start at offset zero. For offset
checks see [complete rankings](#complete-rankings). The table gives
**counted / top-only in ms**, counted first, on edited 10M.

| System | Limit | 0.15 | Serial | 6 | Cached | Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Host | 20 | 3.459 / 3.233 | 3.604 / 3.380 | 2.028 / 1.836 | 0.196 / 0.153 | 22.928 / 0.566 |
| Host | 32 | 3.316 / 3.316 | 3.379 / 3.434 | 2.102 / 2.158 | 0.189 / 0.153 | 22.845 / 0.701 |
| Host | 33 | 3.406 / 3.445 | 3.553 / 3.479 | 2.484 / 2.323 | 0.327 / 0.289 | 22.671 / 0.715 |
| Host | 100 | 3.607 / 3.560 | 3.627 / 3.641 | 2.723 / 2.339 | 0.428 / 0.377 | 22.783 / 1.282 |
| Host | 256 | 3.820 / 3.809 | 4.096 / 3.912 | 2.481 / 2.402 | 0.835 / 0.614 | 23.159 / 2.531 |
| Host | 1000 | 5.383 / 5.492 | 5.554 / 5.585 | 4.184 / 4.243 | 2.401 / 2.355 | 24.382 / 6.171 |
| VM | 20 | 3.934 / 3.774 | 4.042 / 3.814 | 1.820 / 1.549 | 0.146 / 0.113 | 21.841 / 0.554 |
| VM | 32 | 3.813 / 3.801 | 3.832 / 3.814 | 1.633 / 1.580 | 0.141 / 0.116 | 21.099 / 0.663 |
| VM | 33 | 3.883 / 3.867 | 3.897 / 3.943 | 1.726 / 1.582 | 0.241 / 0.215 | 20.960 / 0.674 |
| VM | 100 | 4.031 / 3.981 | 4.031 / 4.000 | 1.670 / 1.659 | 0.327 / 0.298 | 21.282 / 1.258 |
| VM | 256 | 4.357 / 4.302 | 4.341 / 4.325 | 2.007 / 1.985 | 0.612 / 0.583 | 21.701 / 2.292 |
| VM | 1000 | 5.865 / 5.852 | 5.844 / 5.867 | 3.542 / 3.605 | 2.154 / 2.149 | 22.832 / 6.189 |

On both systems six workers beat Tantivy at every limit when
counting. For hits alone Tantivy led through 100. At 256 and 1,000
the six-worker median was lower. With `top_k` first, the 33-hit
median for six workers was 2.00 ms on the host and 1.73 ms in the
VM. We have no native top-first run to compare with those times.

Starting directly at 33 in `first33` gives a different warm result.
After the counted calls, the host's five-repeat top-only medians
were 5.067 ms serial, 2.942 with four workers, 2.905 with eight,
0.292 cached and 0.963 for Tantivy. The corresponding VM medians
were 3.881, 1.983, 1.660, 0.219 and 0.679 ms. This block has a
different query history and ran at a different time from `deep`.
The cached calls can reuse validated counts and skip a primary
checksum when an impact summary suffices. They still check the
primary list on fallback.

### How much did the slowest searches vary?

For the `tail` block we measured 101 warm searches per collector in
each of six fresh processes per mode. Within each process the p95
is the 96th sorted observation, the p99 the 100th. The first three
columns of times give medians across the six processes, **counted /
top-only in ms**, on edited 10M at limit 33. The ranges show how far
apart the six p99s were. CPU in ms and RSS cover whole processes.

| System | Mode | p50 | p95 | p99 | Count p99 range | Top p99 range | CPU | RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Host | 0.15 | 3.33 / 3.29 | 3.79 / 3.75 | 3.99 / 4.04 | 3.78–6.21 | 3.86–4.60 | 732.1 | 95.3 |
| Host | Serial | 3.41 / 3.34 | 4.12 / 3.75 | 5.37 / 4.14 | 4.14–5.76 | 3.41–5.89 | 731.4 | 85.3 |
| Host | 4 | 2.02 / 1.93 | 2.33 / 2.13 | 2.38 / 2.24 | 2.04–6.93 | 2.06–7.18 | 1256.5 | 85.4 |
| Host | 8 | 1.86 / 1.73 | 2.25 / 2.02 | 2.31 / 2.15 | 2.21–7.97 | 2.01–6.15 | 1575.2 | 85.9 |
| Host | Cached | 0.21 / 0.19 | 0.24 / 0.19 | 0.48 / 0.20 | 0.34–1.20 | 0.19–0.22 | 77.9 | 85.3 |
| Host | Tantivy | 23.74 / 0.68 | 24.17 / 0.75 | 24.55 / 0.78 | 23.68–25.92 | 0.74–0.84 | 2504.5 | 33.4 |
| VM | 0.15 | 4.01 / 3.80 | 4.78 / 4.37 | 4.98 / 4.56 | 4.39–5.80 | 4.24–4.79 | 917.8 | 94.6 |
| VM | Serial | 3.88 / 3.80 | 4.29 / 4.06 | 4.52 / 4.38 | 4.03–5.15 | 4.01–5.08 | 860.1 | 84.6 |
| VM | 4 | 1.79 / 1.61 | 2.10 / 1.78 | 2.20 / 1.93 | 1.94–2.53 | 1.73–2.66 | 1187.3 | 84.9 |
| VM | 8 | 1.47 / 1.41 | 1.96 / 1.74 | 2.24 / 1.96 | 1.84–2.85 | 1.28–2.33 | 1719.7 | 85.1 |
| VM | Cached | 0.23 / 0.18 | 0.24 / 0.18 | 0.27 / 0.19 | 0.27–0.28 | 0.19–0.20 | 121.0 | 84.6 |
| VM | Tantivy | 21.96 / 0.64 | 22.26 / 0.68 | 22.40 / 0.71 | 22.10–23.93 | 0.71–0.75 | 2344.7 | 31.9 |

**Eight workers cut p99 at a CPU cost.** Against 0.15, p99 fell
in five of six host rounds for each collector and in all six VM
rounds for both. The paired median reductions were 1.53 / 1.78 ms
on the host and 2.92 / 2.61 ms in the VM. Median paired ratios of
process CPU time were 2.01× and 1.91×. Each parallel process also
made one extra untimed reference search.

The highest counted p99 with eight workers on the host was
7.97 ms, above every 0.15 process. Serial counted p99
improved in only two of six host pairs, with a median increase of
0.71 ms. The VM saw a 0.29 ms paired reduction. Six processes
leave considerable uncertainty about rare delays.

With two, five or eleven repeats, both p95 and p99 equal the maximum
within a process. Those shorter blocks are useful for comparing
medians. They cannot establish a change in tail latency.

## What the timers cover

The [Blood driver](https://github.com/angristan/tallyho/blob/cc5cedf745fb01ba18b84142b9d71ba3f648ec70/bench/main.blood) opens an existing index, plans
inside the query call and returns stable IDs. Counted search returns the
exact total and the page. Top-only returns the page. The
[native Rust driver](https://github.com/angristan/tallyho/blob/cc5cedf745fb01ba18b84142b9d71ba3f648ec70/tests/native-tantivy/src/main.rs) uses Tantivy
0.26.2's `TopDocs` with and without `Count`. It constructs the query and
looks up stored IDs outside the search timer. All queries in this timing
comparison use `tantivy_norms`. Tallyho keeps live statistics and `f64`
arithmetic. The [full score comparison](#complete-rankings) also tests
physical statistics and `f32`.

**Open + first** adds opening the reader to the first search in the
process. These intervals exclude process startup, decoding the request
and returning JSON. A fresh reader has no previous posting checks.
The OS may already have the file pages cached. We left the page cache
alone and used the same index files for every trial. Results with
the top-only collector first come from separate processes. The native
driver always runs the counted collector first.

For warm results each process measures the first call, then repeats
that collector on the same query. It reports nearest-rank percentiles
of the repetitions. Only then does it switch collectors. The first
call of the second collector benefits from the first collector's work.
Both drivers compare repeats with the first call, including any
total. The [Rust driver](https://github.com/angristan/tallyho/blob/cc5cedf745fb01ba18b84142b9d71ba3f648ec70/tests/native-tantivy/src/main.rs#L265-L287)
compares document addresses and numeric scores. It resolves the
stored IDs once per collector after the repetitions. The
[Blood driver](https://github.com/angristan/tallyho/blob/cc5cedf745fb01ba18b84142b9d71ba3f648ec70/bench/main.blood#L17-L22) compares IDs and
score bits. It also checks that the two collectors agree. For
cached and parallel counted searches it checks the total and page
against ordinary `search` **after** timing the entire request.

The tables report medians across measured processes. Paired differences
use the same round and collector order. A difference of medians can
differ from the median paired difference. Each configuration has one
discarded warm-up round. We used a Williams design within each
combination of block, index, state and first collector. Every mode
appears equally often in every position and immediately follows each
other mode equally often. For any two modes, each runs first in half
the rounds. Case order reverses in alternate rounds. This balances
order within each case; the host and the page cache can still change
between cases.

We compare native counted and top-only IDs separately: the
collectors can order ties or round scores differently. The
[per-round data](parity-016.json) include the warm-ups, worker counts,
flags, startup load averages and whole-process counters.

| Block | Queries, in order | Rounds | Repeats per collector | First collector |
| --- | --- | ---: | ---: | --- |
| `wide` | Seven ticket queries or four ordered queries, then five more limits on the common term for ordered indexes | 10 | 101 / 11 / 5 for 100K / 2M / 10M | Counted |
| `deep` | `w0`, limits 20, 32, 33, 100, 256, 1,000 | 10 / 8 | 5 | Counted / top-only |
| `first33` | `w0`, limit 33 only | 12 / 10 | 5 | Counted / top-only |
| `width` | Same, edited snapshots only | 14 each | 2 | Each in turn |
| `tail` | Same, edited snapshots only | 6 | 101 | Counted |

All three workloads have clean and edited copies. The 100 batches
replace eight documents and delete two each. The 100K tickets have
two text fields, tags and numbers. The 2M and 10M documents have
ordered IDs and a single body field. Asking for 33 hits crosses the
[32-hit summary boundary](../search/impact.md#reusing-a-validated-summary).
The 33rd hit in `wide` or `deep` follows earlier searches for `w0`;
only `first33`, `width` and `tail` start at 33.

`old` and `new` use serial opening and ordinary collectors. `p4`, for
example, runs `open_index_parallel`, `search_parallel` and `top_k_parallel`
on a four-worker pool. Each phase can independently fall back to serial
work. `open` splits only opening. `validate` uses both parallel collectors
on a serially opened reader. `cached` uses serial opening and opts into
reusing validated impact summaries for both collectors. A later change
to primary bytes can go undetected. Reserve this option for immutable
snapshots whose integrity the application can guarantee.

The Linux host used Blood 0.0.23 for continuity with the
[0.15 measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-015.md). The offline Linux VM used the
project's pinned Blood 0.0.25. Both used x86-64 static release builds,
a generic CPU target, optimization level 3 and LTO off. The optimized
Rust comparator was identical in both. Each series had eight logical
CPUs available, numbered 0–7. The host was shared. Compare versions
within an environment; the two series also differ in storage and
scheduling.

### System load and I/O

Each system ran 1,730 processes: 150 warm-ups and 1,580 measured.
The measured processes made 221,712 timed searches and 2,444 extra
untimed reference searches. File input and page faults include the
whole measured process. The load columns follow the five blocks in
order. Maximum RSS from `wait4` can include memory inherited from the
launcher, particularly for the smaller indexes.

| System | One-minute load at block starts | Major faults | File input blocks | Minor faults |
| --- | ---: | ---: | ---: | ---: |
| Host | 4.8 / 8.2 / 8.9 / 10.1 / 10.4 | 96 | 427,120 | 6,424,819 |
| VM | 0.7 / 0.9 / 1.6 / 1.9 / 2.0 | 440,782 | 0 | 6,673,813 |

Eight measured host processes reported a major fault. Two Tantivy
processes on clean 10M in `wide` accounted for 90 of 96 major faults
and 416,760 of 427,120 input blocks. In the VM, every measured
process reported major faults and none reported input blocks. The
counters describe what Linux attributed to the processes. We cannot
infer how many reads reached physical storage from them.

## Returned pages

These comparisons use the actual collectors on the six timed
snapshots. The [exhaustive comparison](#complete-rankings) below
instead uses matched scoring options and a common rule for ties.
`Identical order` and `Same set` count pages. `Same position` counts
IDs at the same rank, `Shared IDs` counts IDs anywhere on both pages.

| Page | Comparison | Identical order | Same set | Same position | Shared IDs |
| --- | --- | ---: | ---: | ---: | ---: |
| 20 hits | Tallyho and counted Tantivy | 5/30 | 14/30 | 220/600 | 363/600 |
| 20 hits | Tallyho and top-only Tantivy | 5/30 | 14/30 | 220/600 | 363/600 |
| 20 hits | Both Tantivy collectors | 30/30 | 30/30 | 600/600 | 600/600 |
| 32–1,000 hits | Tallyho and counted Tantivy | 0/20 | 8/20 | 913/5,684 | 5,629/5,684 |
| 32–1,000 hits | Tallyho and top-only Tantivy | 0/20 | 8/20 | 913/5,684 | 5,629/5,684 |
| 32–1,000 hits | Both Tantivy collectors | 20/20 | 20/20 | 5,684/5,684 | 5,684/5,684 |

**Different IDs on the timed pages were tied at the cutoff.** Each native collector
shared 5,992 of 6,284 returned IDs with Tallyho, counting each page
separately. The same 22 of 50 pages had identical sets; five matched
in order. We [rescored every returned ID](cutoffs-016.json) on the
host. All 292 appearances unique to each side scored exactly at the
cutoff on **both** sides. Of 2,027,068 pairs of shared hits that
both engines ordered strictly, none reversed. The counts include
repeated comparisons at different limits.

For example, the edited 10M `quasar` pages shared no IDs. Both
engines found the same 2,540 hits tied for first. On 46 of 50 pages,
requesting 10,000 hits let us see the entire group tied at the
original cutoff. Grouping by score within each engine and sorting
the IDs inside each tie produced identical groups down to the
cutoff, even though the numerical cutoffs differed. The four
filter-only pages had more than 10,000 hits with
score zero. We checked the returned IDs without enumerating every
tie on those four pages.

**Scores can differ even between Tantivy collectors.** They returned
the same ordered IDs on all 50 pages. On the common four-term OR,
four scores on clean 2M, two on clean 10M and one on edited 10M
differed by one `f32` step between counted and top-only. All seven
hits were strictly above the cutoff. One top-only score also changed
with the limit: for `d01837625` on clean 2M the bits were `0x40080682`
at 20 and `0x40080683` at 10,000. The latter matched the counted score
and a direct seek. These checks do not isolate the reason for the
top-only differences.

**That agreement ends deeper in the ranking.** We also compared
the entire pages at limit 10,000, once for each of the 30 queries
and snapshots. Each collector returned 283,599 hits in total.
Tallyho and counted Tantivy shared 257,425 hits with 1,306 strict
reversals. Against top-only Tantivy the figures were 257,426 and
1,314. All reversals came from OR queries. For instance, on edited
2M, Tallyho placed `d01931254` before `d00589649` at ranks 162 and
163. Counted Tantivy placed them at 164 and 163.

The two native collectors themselves had 80 strict reversals and
shared all but one hit per side. On clean 10M the counted collector
returned `d05749557` and top-only returned `d01788931` instead.
See `at_10000` in [the data](cutoffs-016.json) for the counts and
witnesses. These queries keep Tallyho's default live statistics and
`f64` scoring. The matched scoring experiment below uses other settings.

To repeat the check, run the `wide` queries with one repeat and
one Blood worker. For each of the 30 distinct query and snapshot
combinations, increase the limit to 10,000, then restore the original
query and set `allowed_ids` to the sorted union of returned IDs across
the **measured** limits and collectors. Set `limit` to the size of
that union. Run the Blood benchmark with this single query and pass
the query object alone to
[`native-tantivy score`](https://github.com/angristan/tallyho/blob/cc5cedf745fb01ba18b84142b9d71ba3f648ec70/tests/native-tantivy/src/main.rs#L342-L388).
This rescored 4,791 query–ID combinations. Each native lookup starts
a new scorer in the original segment. Its score matched the counted
collector on each of that collector's returned hits.

### Scoring options at 10,000 hits

We kept the same documents, requests, native pages and bucketed
lengths. We varied two [scoring options](../search/scoring.md#tantivy-comparisons)
on the host. **Live** counts surviving rows. **Physical** sets
`tantivy_stats`, which includes superseded rows in segments that
still have live documents. `f32` enables `tantivy_f32`. All four
settings use `tantivy_norms`. Here each pair of numbers compares
Tallyho with native **counted / top-only**. Score differences count
only shared IDs. A reversal requires a pair of shared hits ordered
strictly both ways, in opposite orders.

| Statistics | Precision | Shared hits | Unequal scores | Strict reversals | Pages with a reversal |
| --- | --- | ---: | ---: | ---: | ---: |
| Live | `f64` | 257,425 / 257,426 | 240,840 / 240,841 | 1,306 / 1,314 | 4 / 5 |
| Live | `f32` | 257,425 / 257,426 | 121,102 / 123,764 | 1,188 / 1,195 | 3 / 3 |
| Physical | `f64` | 257,425 / 257,426 | 240,840 / 240,841 | 18 / 30 | 1 / 3 |
| Physical | `f32` | 257,425 / 257,426 | 56 / 5,562 | 0 / 2 | 0 / 1 |

**The choice of statistics mattered most on these pages.** With
`f64`, switching from live to physical statistics cut reversals
against counted Tantivy from 1,306 to 18. Switching only the
precision left 1,188. With both options, all 1,306 pairs agreed
with counted Tantivy. Against top-only, 1,302 of the original 1,314
pairs agreed and 12 became ties. Two **new** reversals appeared on
the edited 10M four-term OR. Tallyho placed `d08837446` above both
`d02341862` and `d07822722`. Top-only Tantivy placed it below both.
The score gap on each side was one `f32` step.

Even with both options, 56 shared hits differed in score against
counted Tantivy and 5,562 against top-only. The differences were
one or two `f32` steps, all on four-term OR queries. The cutoff
scores matched on all 30 pages in that configuration.

All four settings returned the same Tallyho ID set for each request.
Only five sets matched Tantivy and none matched in order. The flags
leave Tallyho's ascending ID rule for ties in place. This comparison
measures rankings only: `tantivy_f32` also changes which collectors
can run. These snapshots precede compaction. The
[compacted ticket index](#where-tantivy-differs) shows why the flags
alone cannot guarantee the same rankings on other indexes.

To reproduce the [four comparisons](scoring-016.json), use `queries`
from [the timing data](parity-016.json). Take the first seven ticket
queries and the first four queries for each ordered workload in
`wide` order. Set each limit to 10,000. Run both snapshots with one
worker, ordinary collectors and one repeat. Use `flags` from the
comparison for the booleans. For each page intersect the IDs, sort
by Tallyho score and break ties by native score. Count strict
inversions in the resulting native scores. Repeat for each native
collector. Each query contributes one comparison per snapshot.

## Reader allocations

The [allocation driver](../../tests/allocations.blood) measures what
the calling thread allocated during a serial open and each subsequent
query. A separate process runs each collector. These cumulative charges
exclude file mappings and cannot measure peak resident memory.

| Fixture | Clean, both versions (bytes) | Edited, 0.15 → 0.16 (bytes) | Edited, allocations | First counted / top-only (bytes, edited) |
| --- | ---: | ---: | ---: | ---: |
| 100K tickets | 3,785,760 | 7,016,503 → 6,916,423 | 7,515 → 7,505 | 98,009 / 98,009 |
| 2M | 517,256 | 4,805,244 → 2,804,924 | 2,558 → 2,518 | 100,817 / 70,417 |
| 10M | 2,309,928 | 15,904,764 → 5,903,164 | 5,284 → 5,084 | 120,017 / 89,617 |

For the edited 10M index, 200 fewer allocations saved **10,001,600
bytes**. Compact bases now use the hidden-row bitmap directly. The old
reader also allocated a byte per row. To compute exact live lengths the
reader visits the smaller set: hidden rows to subtract from validated
physical totals, or visible rows to sum. Clean opens cost the same.
For `timeout` at 20 hits on tickets and `w0` at 33 on both ordered
indexes, all first and repeated serial query counters matched 0.15.
See the [individual counters](resources-016.json).

### Temporary storage during parallel work

Two instrumented host tests compared the first corrected 0.16
implementation (`4b5a00d`) with `cc5cedf`. They measure specific
allocations and completed work. Neither is a process memory benchmark.

- **Long edit history.** Five disjoint 16,384-row batches followed by
  512 single replacements left 81,920 live rows. Eight alternating
  `red` and `blue` clauses needed 4,136 term records. With two workers,
  charges for constructing the term vectors fell from 463,448 to
  233,168 bytes. With five workers on a twelve-thread pool they fell
  from 463,536 to 233,704. The first worker now transfers its vector
  to the caller. The other workers hold portions of at most 256 bases
  at a time. The [merge test](../../tallyho/search/parallel_query_tests.blood)
  also checks that merging into the reserved vector makes no allocation.
- **Failed open.** We committed 24 copies of `mapped_fixture(6144)`
  and damaged the newest map's first byte. At width two the earlier
  implementation decoded 12 older directories on every run. The new
  one decoded zero in ten trials. At width twelve the count fell
  from 22 to a median of 10 (range 4–16). Each successful directory
  decode charged 726,672 bytes. The workers check for a newer failure
  between maps. Scheduling affects how much work has already started.
  The [error-order tests](../../tallyho/index/open_parallel_tests.blood)
  exercise both possible failure orders.

The probes measured `std.perf.heap_bytes()` around each
`Vec.with_capacity<OrderedTerm>` and each successful `decode_segment`
in the corresponding revision, summing thread-local differences with
atomic counters. The decode trials alternated which implementation
went first. Serial results above come from uninstrumented engine code.

## Complete rankings

Tallyho reproduced the [0.15 score streams](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-015.json) exactly:
**72 streams, 552 query lists and 782,258,218 matches** per replay.
These counts include repeated documents under different queries and
scoring options. We used five snapshots of each corpus: clean, one
replacement, one deletion, 100 small updates and full compaction after
the updates. All 15 Tallyho `CURRENT` hashes matched the previous study.

The [Blood driver](../../tests/ranked.blood) checks every ID against
the generator's membership masks and compares selected pages with
`visit_ranked`. An independent pass also took the best hits from the
score streams. Ordinary, parallel and cached searches, each with and
without a total, agreed on the order and score bits of all 10,080
selected hits. The counted APIs also agreed on total and generation.

- **Pagination.** We checked 352 offset requests with 3,742 hits per
  collector against slices of seven exhaustive rankings. These include
  limits of zero, offsets past the last match and pages crossing the
  32nd and 256th positions.
- **Weighted queries.** Four more streams covered repeated clauses,
  different boosts and absent terms. All six collectors matched the
  exhaustive scores on 64 lists with 32,607,520 matches. These checks
  are separate from the comparison with Tantivy.

### Where Tantivy differs

After scoring every match and breaking ties by ascending stored ID
in both engines, **all 230 canonical top-20 lists agreed**, including
20 empty lists. Actual native collectors can choose different tied IDs.
This comparison uses [bucketed field lengths and physical statistics](../search/scoring.md#tantivy-comparisons)
and `tantivy_f32` where supported. The fuzzy prefix query retains its
ordinary precision. We repeated each query with the clause order reversed.

A mismatch means Tallyho's score differs from the native scorer's `f32`
widened to `f64`. A reversal requires opposite strict preferences; a tie
on either side excludes that pair. Match counts cover one order across
all five snapshots. The [full audit](ranking-016.json) also reports
score differences, reversal witnesses and `tied_only_by_tv`: pairs
that Tallyho ordered strictly and Tantivy tied.

| Corpus | Matches | Mismatches, forward | Mismatches, reverse | Reversals, forward | Reversals, reverse |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K tickets | 722,550 | 39,762 | 39,762 | 500,692 | 500,692 |
| 2M | 27,035,891 | 8,998 | 13,715 | 0 | 2 |
| 10M | 135,211,307 | 3,987 | 5,967 | 0 | 120 |

**Tickets.** All ticket differences came from the compacted index.
Tantivy reported 5,468,034 body tokens. The surviving documents contained
5,569,941. Both engines counted 517,259 title tokens. After a merge
with deletions, Tantivy can [estimate totals from rounded lengths](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-09.md#why-a-native-merge-changes-ticket-rankings).
Average field length changes the relative weight of a body match.

Using the exact totals in the native statistics provider made all
145,140 compacted ticket scores agree in each order. The diagnostic
changed only token totals. All 46 canonical lists across the three
compacted corpora still agreed and there were no strict reversals.
On the ordered corpora 51 scores on 2M and 309 on 10M still differed
across both orders. The main table keeps the native totals.

**Ordered documents.** All 122 strict reversals came from the same
case: one replacement, four common terms, reverse order. The previous
[0.15 run](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-015.md#one-reversal-in-the-last-scoring-window) found
one on 10M in forward order. Tallyho's scores stayed identical.
Rebuilding the native indexes changed comparison results in 24 of 36
snapshot, statistics and order combinations. Native segment IDs and
grouping can vary, so identical input documents need not reproduce the
same last-bit differences.

### Why addition order matters

We [replayed the four-term OR](traversal-016.json) on all ten ordered
snapshots, forward and reverse. Of **119,819,086 live matches**, 32,193
differed by one representable `f32` step and 474 by two. We could
reproduce **every** aggregate score on both sides from the same native
term contributions just by changing the addition order.

In this exhaustive comparison, Tallyho [visits the clauses in request
order](https://github.com/angristan/tallyho/blob/4b5a00d50cdddef09d153d71f0d730fe02bd7469/tallyho/search.blood#L561-L564) and [rounds each addition
to `f32`](https://github.com/angristan/tallyho/blob/4b5a00d50cdddef09d153d71f0d730fe02bd7469/tallyho/search.blood#L312-L316).
Tantivy 0.26.2's [buffered union](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/query/union/buffered_union.rs#L9-L80)
starts a window at the first remaining physical document ID and consumes
up to 4,096 positions. When a scorer runs out, the last active scorer
takes its slot immediately. That can change the order of the
[single-precision sum](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/query/score_combiner.rs#L38-L54)
within the same window. In these fixtures the order changed in 480 of
29,738 windows. Only 76 had live score differences, all in the last
window of their respective segments. Other inputs can exhaust a scorer
earlier.

Here are the first reversed pairs. Each number is the unsigned bit
pattern of a positive `f32`. The request was `w3 w2 w1 w0`, so the
traversal order `0 3 2 1` means `w3 w0 w1 w2`.

| Corpus | ID | Request sum | Traversal sum | Traversal order |
| --- | --- | ---: | ---: | --- |
| 2M | `d01749685` | 1068330529 | 1068330528 | 0 3 2 1 |
| 2M | `d00149504` | 1068330528 | 1068330529 | 0 3 2 1 |
| 10M | `d00033552` | 1072432607 | 1072432607 | 0 1 2 3 |
| 10M | `d09798857` | 1072432606 | 1072432608 | 0 3 2 1 |

The replay used one native `BooleanQuery` scorer and four independent
term scorers per segment. We advanced them from the start, processing
deleted postings before filtering to live IDs. For each window we
recorded each term's score per document, removing exhausted scorers by
swapping in the last active scorer. We checked the native Boolean score
at every position visited and the exported Tallyho score at every live
match. This establishes that the addition order suffices to explain the
aggregate differences. We did not inspect Tallyho's internal per-term
values.

This result applies to exhaustive traversal. A direct seek can shift
window boundaries. A top-only collector can also take a different path.
Even within Tantivy we observed different counted and top-only score
bits in 12 of 80 lists on 2M and 14 of 80 on 10M. The native audit
checks both returned pages separately.

## Reproduce

Use the [build revisions](validation-016.md#which-code-ran) and the
[benchmark recipe](methods/search.md#prepare-the-workspace) for each
Tallyho version. Use the same compiler for both. For the historical
host series apply the [Blood 0.0.23 override](validation-016.md#reproduce)
to the checkout providing `bench.nix`. Build the
[native comparator](../../tests/native-tantivy/README.md) in release
mode with its lock file. Create `multi` at 100,000 rows and `ordered`
at 2,000,000 and 10,000,000 using the
[fixture recipe](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-013.md#reproduce). Build the initial
Tallyho indexes with the **0.15** `bench-static --stream`. Build the
`ranked` driver separately against **0.16**. Keep the clean copies, apply the
[100 batches](../../tests/native-tantivy/README.md#replay-replacements-and-deletes)
and keep separate mutation masks for the complete rankings. The linked
script cleans up on exit. Save both clean indexes before `mixed`.
Save the two edited copies immediately after `mixed`, **before**
`compact`. Use new directories outside the script’s temporary tree.
Compaction changes the segment layout and can change native scores.
When comparing systems, copy these exact snapshots to both. Independent
Tantivy builds can differ in segment boundaries and order. The two
series here used identical manifests: 524 Tallyho files and 1,968
Tantivy files. We checked their hashes before and after each series.

### Time one request

From the repository root, set `old` and `new` to the benchmark
executables, `th` and `tv` to the two edited 10M index directories.
The following commands run the counted-first case from `first33`.
All four commands get the same query. Use `multi-read` for tickets.

```bash
set -euo pipefail
data=docs/benchmarks/parity-016.json
request() {
  jq -c '{queries:[.queries.large.common_33],repeats:.schedule.first33.repeats}' "$data"
}
request | BLOOD_THREADS=1 taskset -c 0-7 "$old" --json "$th"
request | BLOOD_THREADS=1 taskset -c 0-7 "$new" --json "$th"
request | jq -c '. + {parallel_open:true,parallel_exact:true,parallel_top:true}' |
  BLOOD_THREADS=4 taskset -c 0-7 "$new" --json "$th"
request | taskset -c 0-7 native-tantivy read "$tv"
```

For the full sequence use `schedule` in the order shown above. The
`records` keys give the block, snapshot, first collector and mode;
`names` gives the query order. Resolve each query by name under
`queries`, using `tickets` for `multi`. Apply the flags and thread
counts under `modes`. Set `top_first` only for `top`. The `legend`
describes rotation and units. To extract the twelve measured
open-plus-first times in milliseconds:

```bash
jq '.host.records["first33.large-up.exact.p4"].process[1:] | map(.[1] / 1e6)' "$data"
```

For the [serial allocation check](methods/search.md#measure-allocations)
build the 0.16 `allocations` driver and its `query_input.blood` helper
against each library. Copy each index into a new directory as `index`
and pass that relative path from its parent. Give each fresh process
`BLOOD_THREADS=1` and `{"query": ...}` with one entry from
`serial.queries` in [resources-016.json](resources-016.json).
Run `exact` and `top_k` separately.

### Recheck the scores

Use the `queries`, `snapshots` and `rankings` under `fixtures` in
[ranking-015.json](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-015.json) and six workers. Start with
the listed queries. Turn off `tantivy_norms` if the mode contains
`raw`. Set `tantivy_stats` if it contains `physical` or is exactly
`f32` or `reverse`. Set `tantivy_f32` for modes starting with `f32`
and for `reverse`, except on fuzzy prefix queries. Reverse the clause
arrays for `reverse`. Use the 0.16
[ranked driver](../../tests/native-tantivy/README.md#check-every-matching-score)
and compare the full binary stream, including the count of each list,
with `scores_sha256`. Feed the `f32` and `reverse` streams to
`native-tantivy audit`. Only for the six extra compacted controls, use
the `matched` control's `effective_tokens` as `token_totals` on the
native side. Include only `body` for ordered indexes and `body` and
`title` for tickets. The native driver rejects `owner` and `repo`.

For offset and weighted controls, reuse the [offset pages](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-015.md#checking-offsets)
and [weighted fixtures](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-015.md#weighted-queries) under `after_crc`
in [validation-015.json](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-015.json). Use one repeat on the
0.16 benchmark, checking both collectors in each of three configurations:
ordinary; `parallel_open`, `parallel_exact` and `parallel_top`; and
`cached_exact`, `cached_impacts` and `top_first`. Sort nonnegative scores
by descending value and ascending ID before slicing.

The following checks the four witnesses above with the recorded
individual term scores. It rounds after each addition.

```python
import json
import struct
from pathlib import Path

def f32(bits):
    return struct.unpack("<f", struct.pack("<I", bits))[0]

def bits(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]

rows = json.loads(Path("docs/benchmarks/traversal-016.json").read_bytes())["rows"]
for row in rows.values():
    assert row["unexplained_native"] == row["unexplained_tallyho"] == 0
    for hit in row["witnesses"]:
        for order, key in [(range(4), "request_bits"), (hit["order"], "traversal_bits")]:
            score = 0.0
            for i in order:
                score = f32(bits(score + f32(hit["contributions"][i])))
            assert bits(score) == hit[key]
```
