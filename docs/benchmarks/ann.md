# Exact cosine and HNSW on 10k and 100k vectors

These measurements use fixed breadth. For adaptive search and mapped
sidecars, see the [0.8 comparison](ann-08.md).

On 100,000 clustered 48-dimensional vectors, a quantized HNSW reader
with exact reranking returned **994 of 1,000** exact top-ten neighbors
at **0.991 ms** median latency. Exact cosine took **46.291 ms**. On the
uniform control the same settings recovered just **827 of 1,000**.
Increasing `ef` from 200 to 1,000 raised uniform recall to **.995**
and median latency to **5.498 ms**.

Reuse the reader for repeated queries. A fresh reader must load the
graph and check its contents against the current snapshot. For a single
lookup in this study, opening the index and scanning exact vectors was
faster and used less memory.

## How to read the comparison

The [Blood workload](../ann-benchmark.md#workload) uses 100 held-out
queries at each size and distribution. Every query requests ten results.
It repeats the queries with a rotating filter that admits about one
seventh of the documents. Recall@10 is the fraction of the 1,000 exact
IDs recovered across those queries, with each ID counted only for its
own query. The numbers below use exact reranking unless stated otherwise.

Each combination of size and distribution ran once. Times include
the first request and exclude query construction. The [JSON reports](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/scale/ann.json)
retain all 408 groups, including p50, p95, p99, number of hits returned,
reranking on and off, and results after replacements and deletions.
These synthetic vectors test retrieval against an exact reference. They
cannot measure the relevance of a particular text encoder.

## Initial search at ef = 200

Times are milliseconds per request. Filters apply after graph traversal.
Exact search can skip ineligible vectors before computing cosine.

| Corpus | Reader | Recall@10 | p50 | p95 | Filtered recall@10 | Filtered p50 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 10k clustered | Exact | 1 | 4.433 | 4.706 | 1 | 1.389 |
| | Full | .999 | 0.906 | 1.041 | .987 | 0.807 |
| | Quantized | .998 | 0.707 | 0.875 | .987 | 0.559 |
| 10k uniform | Exact | 1 | 4.441 | 4.508 | 1 | 1.399 |
| | Full | .982 | 1.031 | 1.138 | .953 | 0.829 |
| | Quantized | .980 | 0.736 | 0.855 | .957 | 0.656 |
| 100k clustered | Exact | 1 | 46.291 | 50.193 | 1 | 15.650 |
| | Full | .993 | 1.054 | 1.353 | .972 | 0.953 |
| | Quantized | .994 | 0.991 | 1.231 | .969 | 0.821 |
| 100k uniform | Exact | 1 | 42.089 | 42.619 | 1 | 14.155 |
| | Full | .817 | 1.594 | 1.679 | .699 | 1.496 |
| | Quantized | .827 | 1.095 | 1.171 | .712 | 0.990 |

## Search breadth and reranking

At 100k, each cell below gives **recall@10 / median milliseconds** on the
initial index. The two filtered columns show recall with quantization.

| `ef` | Clustered full | Clustered quantized | Uniform full | Uniform quantized | Clustered filtered | Uniform filtered |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | .591 / 0.120 | .587 / 0.098 | .178 / 0.124 | .160 / 0.068 | .115 | .094 |
| 64 | .950 / 0.456 | .950 / 0.405 | .544 / 0.558 | .529 / 0.400 | .778 | .430 |
| 200 | .993 / 1.054 | .994 / 0.991 | .817 / 1.594 | .827 / 1.095 | .969 | .712 |
| 1,000 | .997 / 4.393 | .998 / 3.977 | .993 / 7.391 | .995 / 5.498 | .995 | .978 |

At `ef=10`, filtering the quantized candidates left just 129 clustered
and 144 uniform hits across the 100 queries. At `ef=64` the counts
were 820 and 846. Both `ef=200` and `ef=1000` filled all 1,000 slots.
A full page can still miss a closer neighbor.

At `ef=200`, exact reranking changed unfiltered quantized recall from
.989 to .994 on clustered data and .825 to .827 on uniform data.
Unfiltered p50 went from 0.914 to 0.991 ms and 0.986 to 1.095 ms,
respectively. Reranking can only reorder candidates already found.
Small differences between the two graph variants depend on the data
and graph topology. The apparent advantage of some quantized runs
should be checked on the intended corpus.

## Storage and maintenance

The typed index occupied 8,780,436 bytes at 10k and 87,800,906 bytes at
100k before edits. Both graph variants keep this index, including its
original binary64 vectors. Sidecar sizes below include IDs and digests.
Each update replaced 5% of the original vectors. Each deletion removed
another 5% of the original IDs.

| Corpus | Graph | Initial sidecar bytes | Build (s) | Update sync (ms) | Delete sync (ms) | Final sidecar bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 10k clustered | Full | 4,782,130 | 1.53 | 158.67 | 12.92 | 4,979,515 |
| | Quantized | 1,422,042 | 1.18 | 83.39 | 14.36 | 1,451,405 |
| 10k uniform | Full | 4,783,209 | 2.03 | 214.06 | 12.23 | 4,980,545 |
| | Quantized | 1,423,127 | 1.25 | 109.16 | 15.70 | 1,452,425 |
| 100k clustered | Full | 49,301,888 | 37.14 | 2,473.07 | 122.91 | 51,365,520 |
| | Quantized | 15,702,105 | 23.31 | 1,877.88 | 149.31 | 16,085,755 |
| 100k uniform | Full | 49,368,117 | 41.24 | 3,122.67 | 119.36 | 51,435,324 |
| | Quantized | 15,769,354 | 16.83 | 1,551.82 | 134.29 | 16,156,663 |

Graph timings exclude sidecar reads and writes and the separate typed
commit. With 100k clustered documents the typed commits took 572.66,
20.63 and 0.38 ms for build, update and deletion. Every sync checks
the whole snapshot; only changed vectors need insertion. Retired nodes
can remain as routing points until [graph compaction](../hnsw.md#mutations-and-storage).
The final graphs here still include retired nodes.

At `ef=200`, unfiltered quantized recall on the 100k clustered corpus
was .994 initially, .992 after replacement and .993 after deletion.
Uniform recall was .827, .827 and .843. The benchmark recomputed the
exact reference at each phase and checked for duplicate, deleted and
ineligible results.

## Fresh readers after both changes

Medians of three fresh processes per mode. RSS is the Linux process
high-water mark, including transient loading and synchronization
buffers. At 100k the final snapshot contains 95,000 live documents.
Each timed search is the first unfiltered request after opening.

| Corpus | Reader | Peak KiB | Open (ms) | Load graph (ms) | Sync (ms) | First query (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 10k clustered | Exact | 39,860 | 22.72 | — | — | 4.396 |
| | Full | 56,244 | 22.35 | 48.76 | 12.07 | 0.982 |
| | Quantized | 49,772 | 22.68 | 18.18 | 14.56 | 0.992 |
| 10k uniform | Exact | 39,936 | 23.34 | — | — | 4.675 |
| | Full | 56,244 | 23.08 | 49.84 | 12.11 | 1.515 |
| | Quantized | 49,820 | 23.36 | 18.73 | 14.81 | 1.399 |
| 100k clustered | Exact | 348,916 | 208.03 | — | — | 41.291 |
| | Full | 514,404 | 207.62 | 818.23 | 122.29 | 1.241 |
| | Quantized | 444,588 | 210.02 | 313.62 | 138.06 | 1.209 |
| 100k uniform | Exact | 348,976 | 204.42 | — | — | 40.762 |
| | Full | 514,884 | 204.99 | 753.21 | 120.09 | 2.062 |
| | Quantized | 444,868 | 207.50 | 282.31 | 136.85 | 1.936 |

At 100k clustered, quantization reduced the initial sidecar by 68% and
fresh reader peak by 14% relative to full HNSW. The quantized reader
still used about 93 MiB more than exact. The combined workload process
including construction, exact reference and both graphs peaked at
622,764 KiB for 100k clustered and 622,788 KiB for 100k uniform.

## Reproduce

Use the [same optimized benchmark executable](scale.md#reproduce) as
the native lexical comparison and the [ANN instructions](../ann-benchmark.md).
The runs used logical CPU 4 on 25 December 2026 with a private tmpfs
and warm filesystem cache. For each combination below pass a new
directory, run three `--ann read` processes per mode, then remove the
directory. Record process high-water marks with Linux `wait4` or GNU
time. The saved reader summaries omit the hit arrays after confirming
they were identical across repetitions for each mode.

```sh
set -eu
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
for n in 10000 100000; do
  for distribution in clustered uniform; do
    key=$n-$distribution
    taskset -c 4 ./bench-th --ann all "$distribution" "$n" 100 "$scratch/$key" > "$key.json"
    for mode in exact full quantized; do
      for i in 1 2 3; do
        /usr/bin/time -f 'peak_rss_kib=%M' taskset -c 4 ./bench-th --ann read \
          "$mode" "$distribution" "$scratch/$key" > "$key-$mode-$i.json"
      done
    done
  done
done
```
