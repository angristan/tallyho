# Vector search in Tallyho 0.8

On 100,000 uniform vectors, the quantized graph found **993 of 1,000**
exact neighbors with a filter, up from 527 at fixed `ef=100`. Median
latency rose from **0.386 to 4.655 ms**. The adaptive default met 98%
mean recall@10 in all 24 cases across graph types, distributions,
filters and index changes. The worst individual query recovered eight
of its ten neighbors.

Use a retained graph for repeated queries. Even with [mapped
loading](../ann.md#open-a-saved-cache), a fresh process got its first
answer faster with an exact scan. For an explicit latency budget,
measure `adaptive: false` against your own vectors and filters.

## Recall and latency

The [native workload](../ann-benchmark.md#workload) uses 100 held-out
vectors per distribution, each with 48 dimensions. Each query runs once
unrestricted and once with a rotating tag that admits about one seventh
of the documents. The reference is an exact cosine scan **after** applying
the same filter. Recall@10 counts matching IDs for each query, then divides
the total by 1,000. These are synthetic vectors. The experiment measures
agreement with exact search. It does not evaluate human relevance.

All graph columns use exact reranking. Each cell gives **recall@10 /
p50 milliseconds** on the initial index. The p50 is the 50th fastest
of all 100 searches, including the first query.
For a direct comparison, fixed 100 and adaptive 100 both rerank at most
100 eligible vectors. The 200 and 1,000 columns show the effect of spending
more on fixed search. The 0.7 benchmark included those two settings.

| Distribution / graph | Filter | Fixed 100 | Fixed 200 | Fixed 1,000 | Adaptive 100 | Exact, ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Clustered / full | No | 0.976 / 0.537 | 0.993 / 0.905 | 0.997 / 3.636 | 0.997 / 1.871 | 43.73 |
| Clustered / full | Yes | 0.924 / 0.451 | 0.972 / 0.727 | 0.997 / 2.578 | 0.998 / 4.250 | 14.09 |
| Clustered / quantized | No | 0.982 / 0.386 | 0.994 / 0.690 | 0.998 / 2.966 | 0.998 / 1.459 | 43.73 |
| Clustered / quantized | Yes | 0.925 / 0.295 | 0.969 / 0.483 | 0.995 / 2.007 | 0.997 / 3.006 | 14.09 |
| Uniform / full | No | 0.643 / 0.749 | 0.817 / 1.520 | 0.993 / 6.641 | 0.986 / 4.476 | 43.45 |
| Uniform / full | Yes | 0.523 / 0.679 | 0.699 / 1.284 | 0.971 / 5.573 | 0.996 / 8.114 | 14.03 |
| Uniform / quantized | No | 0.647 / 0.462 | 0.827 / 0.943 | 0.995 / 4.409 | 0.994 / 2.578 | 43.45 |
| Uniform / quantized | Yes | 0.527 / 0.386 | 0.712 / 0.735 | 0.978 / 3.283 | 0.993 / 4.655 | 14.03 |

The [adaptive search](../ann.md#candidate-limits-and-filters) widened
the initial graph request to 894 candidates without a filter and about
1,660 on average with one. It can traverse rejected nodes to reach
eligible ones. A full page can still miss a better result. For example,
the uniform quantized graph at fixed 200 returned all 1,000 filtered
hits but recovered only 712 exact neighbors.

For clustered data a fixed search can be an attractive trade. On the
unfiltered quantized graph, raising recall from 0.982 to 0.998 cost
about 1.07 ms per query. On the uniform control, 1,000 fixed candidates
beat adaptive recall slightly without a filter and fell short with one.
The quantized graph and the full graph can take different routes; this
experiment gives no general advantage in recall to either precision.

## After replacements and deletions

We replaced 5,000 vectors, then deleted 5,000 other vectors. Each phase
reopened the typed index, computed new exact answers and synchronized
both graphs. Cells show adaptive mean recall@10 **unfiltered / filtered**.
The last column is the lowest overlap on any one query across all three
phases and both filter settings.

| Distribution / graph | Build | Replace | Delete | Worst |
| --- | ---: | ---: | ---: | ---: |
| Clustered / full | 0.997 / 0.998 | 0.997 / 0.998 | 0.997 / 0.999 | 9/10 |
| Clustered / quantized | 0.998 / 0.997 | 0.998 / 0.998 | 0.998 / 0.998 | 9/10 |
| Uniform / full | 0.986 / 0.996 | 0.988 / 0.997 | 0.988 / 0.998 | 8/10 |
| Uniform / quantized | 0.994 / 0.993 | 0.992 / 0.993 | 0.994 / 0.994 | 9/10 |

All 2,400 adaptive searches returned ten hits. None performed an exact
fallback. With other filters a short page can trigger a full scan.
The [trial data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ann-08.json) also cover search without reranking,
fixed reranking, p95 and p99. All 204 shared control measurements matched 0.7
on recall and number returned, including 12 exact controls.
The four final graph sidecars matched 0.7 byte for byte.

## Graph construction

The table gives **0.7 / 0.8** times in seconds. Each operation ran once
per graph. Both versions used 12 neighbors and `ef_construction=80`.
These timers start with an open typed index. Updates and deletes use
the owned cache and exclude reading and saving it. The last column
counts the initial sidecar alone. The shared typed index holds the
original vectors needed for reranking.

| Distribution / graph | Build, s | Replace, s | Delete, s | Sidecar, bytes |
| --- | ---: | ---: | ---: | ---: |
| Clustered / full | 23.47 / 21.13 | 2.067 / 2.015 | 0.125 / 0.127 | 49,301,888 |
| Clustered / quantized | 14.09 / 11.87 | 1.207 / 1.142 | 0.149 / 0.153 | 15,702,105 |
| Uniform / full | 33.47 / 30.98 | 2.918 / 2.805 | 0.127 / 0.128 | 49,368,117 |
| Uniform / quantized | 19.42 / 16.58 | 1.515 / 1.482 | 0.150 / 0.155 | 15,769,354 |

Building was faster in each pair. The small deletion times increased
in all four pairs. These single observations cannot establish the size
of either effect across runs.

## Fresh readers

These are medians of seven fresh processes after one warm-up, alternating
the order. Each process opened the **same 0.7 files** after deletion,
with 95,000 live rows. File pages could remain cached. Graph queries use
fixed `ef=200` to compare equal work. Each pair returned identical IDs
and scores. The first-answer column takes the median of the per-process
sum of open, load, sync and first search. It excludes process startup
and printing the answer.

| Distribution / reader | Version | Index open, ms | Graph load, ms | Sync, ms | First search, ms | First answer, ms | Peak RSS, KiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Clustered / exact | 0.7 | 165.69 | — | — | 40.50 | 206.11 | 345,496 |
| Clustered / exact | 0.8 | 142.20 | — | — | 42.78 | 185.09 | 238,980 |
| Clustered / full | 0.7 | 164.01 | 682.73 | 125.89 | 1.15 | 973.28 | 510,952 |
| Clustered / full | 0.8 | 142.27 | 105.06 | 119.40 | 1.17 | 366.76 | 320,448 |
| Clustered / quantized | 0.7 | 166.14 | 277.93 | 146.51 | 1.08 | 591.69 | 441,276 |
| Clustered / quantized | 0.8 | 142.10 | 65.68 | 146.70 | 1.07 | 355.77 | 286,052 |
| Uniform / exact | 0.7 | 161.78 | — | — | 40.45 | 202.27 | 345,484 |
| Uniform / exact | 0.8 | 139.07 | — | — | 42.70 | 181.75 | 238,968 |
| Uniform / full | 0.7 | 164.39 | 710.71 | 125.91 | 1.87 | 1,001.41 | 511,268 |
| Uniform / full | 0.8 | 139.21 | 105.63 | 118.88 | 2.03 | 365.75 | 320,516 |
| Uniform / quantized | 0.7 | 163.77 | 278.83 | 146.92 | 1.76 | 589.57 | 441,532 |
| Uniform / quantized | 0.8 | 139.65 | 67.08 | 148.17 | 1.87 | 357.46 | 286,064 |

The [typed reader](../../tallyho/columns.blood) keeps one copy of eligible
byte values in the column dictionary. The [mapped graph](../../tallyho/hnsw_mapped.blood)
uses the saved coordinates and links directly. It still validates the
frame, IDs and adjacency lists. Synchronization checks row digests and
coordinates against the snapshot, even at the same generation. That work
alone took about 148 ms on the uniform quantized graph. A vector change
can require an owned copy. See [refresh and recovery](../ann.md#refresh-and-recovery).

On that same distribution, exact search itself took 42.70 ms in 0.8,
up from 40.45 ms. Opening the typed index saved about 23 ms, so the
first exact answer still arrived sooner. The timings above do not
include a resident server or an embedding model.

## Grouped conversations

A [separate workload](../passage-benchmark.md) indexed 16 exchanges in
each of 5,000 synthetic conversations. It uses 256-dimensional artificial
vectors, I8 storage, a quantized graph and exact reranking. Each of 100
queries asked for ten distinct sources and one neighboring exchange on
either side. Mean overlap was the same for source IDs and winning passages.
Here the median averages the 50th and 51st times in sorted order.

| Search | Mean overlap | Worst overlap | Median, ms |
| --- | ---: | ---: | ---: |
| Exact | 1.000 | 10/10 | 83.717 |
| Fixed 100 | 0.889 | 0/10 | 1.264 |
| Fixed 500 | 0.978 | 8/10 | 2.648 |
| Fixed 1,000 | 0.984 | 8/10 | 4.454 |
| Adaptive 100 | 0.983 | 8/10 | 2.036 |

All 300 fixed searches preserved the 0.7 order. No unfiltered query
needed a full fallback. A separate query restricted to the first
exchange of each conversation at fixed `ef=10` triggered the expected
exact fallback and matched the reference page. A one-exchange edit reused
79,999 vectors. The saved graph took 612 ms to load in 0.7 and 80 ms
in 0.8 in this single run; synchronization after that edit took 417 and
420 ms respectively.

## Reproduce

Use the [same toolchain and host settings](performance-08.md#reproduce).
The [JSON](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ann-08.json) records revisions, executable hashes and
measurements. The 0.8 timings use `22b48e4dd8ca7e6001a81a058aeb49196dfe3b9b`,
before the final changes to rectangular lexical scoring. The 0.7
baseline is `5941c50e62c11a654d7ed8784cc47e24a078e61c`. We ran the
glibc release benchmark on logical CPU 5, starting with 0.7 for
clustered data and 0.8 for uniform data and grouped search. Each build
and query sweep ran once per distribution. The queries are reused
across configurations, so the 24 cases are paired comparisons.

We repeated the 0.8 workloads with the final `8f5424f` reader. All
recall values, breadths, fallback counts, sidecar bytes, fresh-reader
hits and grouped rankings matched the timed build. The tables keep
the original paired timings.

```bash
# Set old and new to the respective bench.nix output directories.
(
set -eu
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
for distribution in clustered uniform; do
  builds=(old new)
  if [ "$distribution" = uniform ]; then builds=(new old); fi
  for v in "${builds[@]}"; do
    taskset -c 5 "${!v}/bin/bench-th" --ann all "$distribution" 100000 100 \
      "$work/$distribution-$v" > "$distribution-$v.json"
  done
  for mode in full quantized; do
    cmp "$work/$distribution-old/$mode.ann" "$work/$distribution-new/$mode.ann"
  done
  for mode in exact full quantized; do
    for v in old new; do
      taskset -c 5 "${!v}/bin/bench-th" --ann read "$mode" "$distribution" \
        "$work/$distribution-old"
    done
  done
done
for v in new old; do
  taskset -c 5 "${!v}/bin/bench-th" --passage-scale 5000 100 > "groups-$v.json"
done
)
```

For each graph the full round is 0.7 `read`, 0.8 `read`, then 0.8
[`read-fixed` and `read-adaptive`](../ann-benchmark.md#measure-a-fresh-reader).
For exact search use the first two commands only. Run one warm-up round
in reverse order, then seven measured rounds alternating forward and
reverse. The [launcher](../../tests/tantivy.py) records Linux
`wait4().ru_maxrss` in KiB for each fresh process. `readers` in the
JSON file keeps one copy of the ten hits
per case. `passages` stores the arrays of probe measurements in input
order and a SHA-256 of each run's ordered results, encoded as compact JSON.
