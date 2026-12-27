# Vector search at one million rows in Tallyho 0.9

On a million uniform 384-dimensional vectors, adaptive search returned
**995 of 1,000** exact neighbors across 100 unfiltered queries. The 0.8
default found **80 of 1,000** on the same saved graph. Median latency
changed from **20.307 to 30.354 ms**. With the 10% and 1% filters, 0.9
found all 1,000 neighbors in each case.

On the million-row clustered index, ordinary synchronization fell from
**8.211 to 5.315 s**. An application retaining a trusted
[save receipt](../ann.md#reuse-a-verified-pair) reduced it to
**0.801 s**. Opening the index and validating the graph still take
time. Reuse an open reader for repeated searches.

## Recall and latency

Each graph cell shows **recall@10 / p50 ms**. Graph times are medians
of three per-process percentiles from the mapped readers. The two
fixed columns use 0.9. Both adaptive columns use `ef=100`. All four settings rerank
from the stored coordinates. Exact shows p50 ms for an exhaustive
cosine scan over those same I8 vectors with the same filter.

| Corpus | Eligible | Fixed 100 | Fixed 1,000 | Adaptive 0.8 | Adaptive 0.9 | Exact, ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Clustered 1M | All | 0.170 / 1.102 | 0.395 / 7.358 | 0.531 / 9.344 | 1.000 / 22.058 | 1,286.537 |
| Clustered 1M | 10% | 0.137 / 0.838 | 0.372 / 5.181 | 0.653 / 16.128 | 1.000 / 11.424 | 137.220 |
| Clustered 1M | 1% | 0.070 / 0.798 | 0.308 / 4.928 | 0.613 / 19.798 | 1.000 / 3.781 | 21.029 |
| Edited 998K | All | 0.172 / 1.122 | 0.404 / 7.972 | 0.527 / 10.048 | 1.000 / 23.189 | 1,279.314 |
| Edited 998K | 10% | 0.144 / 0.865 | 0.384 / 5.304 | 0.653 / 17.147 | 1.000 / 11.713 | 136.963 |
| Edited 998K | 1% | 0.071 / 0.829 | 0.322 / 5.232 | 0.614 / 20.619 | 1.000 / 4.031 | 23.366 |
| Uniform 1M | All | 0.006 / 1.207 | 0.032 / 11.166 | 0.080 / 20.307 | 0.995 / 30.354 | 1,310.947 |
| Uniform 1M | 10% | 0.003 / 1.000 | 0.034 / 8.357 | 0.131 / 39.786 | 1.000 / 11.989 | 139.858 |
| Uniform 1M | 1% | 0.001 / 0.884 | 0.017 / 8.200 | 0.108 / 42.484 | 1.000 / 3.842 | 21.234 |
| Uniform 131K | All | 0.018 / 0.985 | 0.165 / 8.453 | 0.172 / 6.903 | 0.998 / 6.855 | 172.412 |
| Uniform 131K | 10% | 0.015 / 0.766 | 0.153 / 6.580 | 0.260 / 12.451 | 1.000 / 1.706 | 18.346 |
| Uniform 131K | 1% | 0.018 / 0.725 | 0.129 / 6.336 | 0.250 / 13.327 | 1.000 / 0.746 | 2.700 |

The [workload](../ann-benchmark.md#reuse-a-million-vector-fixture)
uses 100 held-out vectors per corpus. We search with each vector three
times: once unfiltered, once over ten consecutive buckets and once over
a single bucket. The bucket ranges rotate among 100 buckets. Clustered
vectors mix one of 64 centers with noise. Uniform vectors use the noise
alone. The edited and full snapshots start from the same 999,000-row graph.
The 131K control has 131,072 rows. The graphs use `neighbors=5` and
`ef_construction=80`, quantized codes and nine-byte IDs.

On the three largest graphs, unfiltered adaptive search took longer
and recovered more exact neighbors than in 0.8. The 131K control
was close to 0.8 in latency. With either filter, 0.9 improved both
latency and recall on all four graphs.

Recall counts the intersection with each exact top ten, divided by
1,000 across all 100 pages. It measures agreement with exact search on
synthetic data. Human relevance and differences from the original
floating-point vectors require separate evaluation. Fixed searches
can return too few hits. For example, on uniform 1M with a 1% filter,
fixed 100 returned only 92 hits across 100 pages.

## What adaptive search does

- **Without a filter**, 0.9 scans a table of coordinate signs. It
  weights disagreements more heavily where the query has large
  magnitude. On the full graph it selects 11,312 starting slots,
  which can include the greedy entry. It explores a beam of 2,828 and
  reranks at most 100. Screening costs work proportional to the physical
  slot count. It can be much slower than fixed traversal.
- **With these filters**, 0.9 intersects column masks, scores every
  eligible graph code and reranks the best 100. It skips graph
  traversal. At one million live vectors this means scoring 100,000
  or 10,000 quantized vectors per query. Exact search also uses masks
  and decodes each qualifying embedding. On other distributions,
  quantized selection can still miss a winner when more than `ef`
  vectors qualify.

The [eligibility and memory limits](../ann.md#large-quantized-graphs)
matter: both optimizations require the sign table. Small graphs,
smaller dimensions and insufficient budget keep ordinary routing.
The table occupies six 64-bit words per 384D slot, with a conservative
allocation charge of 64,241,664 bytes at one million slots. The charge
must fit both a 64 MiB allowance and the unused graph budget.

The table below gives **p50 / p95 / p99 ms** for adaptive search on
the 0.9 mapped reader.
Worst is the fewest exact neighbors recovered on one page. Breadth
is the mean reported per query. Seeds and directly scored slots are
totals over 100 queries. A zero means the corresponding path was unused.

| Corpus | Eligible | Latency, ms | Worst / 10 | Breadth | Sign seeds | Filtered slots |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Clustered 1M | All | 22.058 / 22.887 / 23.654 | 10 | 2828 | 1,131,200 | 0 |
| Clustered 1M | 10% | 11.424 / 11.689 / 15.167 | 10 | 100 | 0 | 10,000,000 |
| Clustered 1M | 1% | 3.781 / 3.894 / 3.937 | 10 | 100 | 0 | 1,000,000 |
| Edited 998K | All | 23.189 / 23.580 / 26.314 | 10 | 2825 | 1,130,000 | 0 |
| Edited 998K | 10% | 11.713 / 12.331 / 12.506 | 10 | 100 | 0 | 9,980,000 |
| Edited 998K | 1% | 4.031 / 4.272 / 4.614 | 10 | 100 | 0 | 998,000 |
| Uniform 1M | All | 30.354 / 32.721 / 33.941 | 9 | 2828 | 1,131,200 | 0 |
| Uniform 1M | 10% | 11.989 / 12.525 / 12.626 | 10 | 100 | 0 | 10,000,000 |
| Uniform 1M | 1% | 3.842 / 3.960 / 4.022 | 10 | 100 | 0 | 1,000,000 |
| Uniform 131K | All | 6.855 / 7.023 / 7.097 | 9 | 1024 | 409,600 | 0 |
| Uniform 131K | 10% | 1.706 / 1.768 / 1.788 | 10 | 100 | 0 | 1,310,745 |
| Uniform 131K | 1% | 0.746 / 0.798 / 0.812 | 10 | 100 | 0 | 131,072 |

Across these 1,200 query cases, 0.9 returned 12,000 hits and recovered
11,993 exact neighbors, up from 4,592 in 0.8. No 0.9 adaptive query
fell back to an exact scan. Both clustered snapshots matched the exact
ordered IDs and scores on all 600 pages. For each of the 12 settings,
the driver hashes all 100 pages together, including page lengths, IDs
and binary64 scores. The 2,400 fixed-breadth pages also matched 0.8
across both breadths, including short pages.

## Fresh readers

These are medians of **three separate processes** per row, with the
same files. We did not evict file pages or require them to be resident.
Times are in seconds. Open covers the typed snapshot. Load reads and
validates the sidecar. Sync checks its association with the snapshot
and prepares search data. The last time column adds all three and the
first **fixed** `ef=100` query
in each process before taking the median. It excludes process startup,
benchmark bookkeeping, reference loading and JSON output.

| Corpus | Reader | Open | Load | Sync | Through first | Peak RSS, MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Clustered 1M | 0.8 mapped | 1.492 | 1.370 | 8.211 | 11.074 | 3,040 |
| Clustered 1M | 0.9 mapped | 1.425 | 1.087 | 5.315 | 7.786 | 3,014 |
| Clustered 1M | 0.9 owned | 1.415 | 1.673 | 5.309 | 8.405 | 3,580 |
| Clustered 1M | 0.9 receipt | 1.404 | 1.025 | 0.801 | 3.240 | 3,033 |
| Edited 998K | 0.8 mapped | 1.743 | 1.889 | 8.466 | 12.138 | 3,085 |
| Edited 998K | 0.9 mapped | 1.481 | 1.305 | 5.392 | 8.187 | 3,059 |
| Edited 998K | 0.9 owned | 1.497 | 1.957 | 5.380 | 8.904 | 3,625 |
| Edited 998K | 0.9 receipt | 1.586 | 1.431 | 0.831 | 3.831 | 3,078 |
| Uniform 1M | 0.8 mapped | 1.392 | 1.813 | 8.245 | 11.376 | 3,040 |
| Uniform 1M | 0.9 mapped | 1.399 | 1.380 | 5.035 | 7.740 | 3,013 |
| Uniform 1M | 0.9 owned | 1.348 | 2.034 | 5.021 | 8.431 | 3,592 |
| Uniform 1M | 0.9 receipt | 1.366 | 1.282 | 0.853 | 3.503 | 3,034 |

RSS covers the entire reader process, including subsequent queries,
allocator retention and resident mapped pages. It can exceed the
logical graph budget. Exact search in one fresh process on clustered
1M took **3.144 s** for opening plus its first unfiltered query.

On that snapshot, the receipt shortened the median time through the
first fixed query by 58% compared with ordinary 0.9 mapped loading.
Across three processes per mode, sync took 5.272–5.321 s
for ordinary mapped loading and 0.798–0.873 s with a receipt.
For one request, opening and loading the graph can take longer than
an exact scan. With a reader already open, unfiltered adaptive search
took 22.058 ms at p50, versus 1,286.537 ms for an exact scan.

Ordinary sync checks every live association. It reuses the saved slot
and digest tables and uses bounded buffers to check projected vectors.
A receipt binds the verified graph trailer to the snapshot metadata
and the digest of each complete segment file. The reader still reads
those files. It can skip all per-vector comparisons for a matching
pair. A missing or stale receipt takes the full path.

**Keep the receipt in trusted application state, separately from the
cache.** The checksum does not authenticate a receipt. The CLI uses
ordinary synchronization. Creating the clustered 1M receipt by
saving an already synchronized mapping took 1.682 s,
including publication of the sidecar. Owned, ordinary mapped and
receipt-backed readers returned identical pages and scores.

## Growth, edits and capacity

We built two graphs from scratch. Ingest covers generation, encoding
and commits of up to 10,000 rows each. A separate process builds and saves
the graph. Wall time and peak RSS cover that process.
Each build reproduced the previously generated index files and saved
graph byte for byte.

| Corpus | Ingest, s | Build, s | Save, s | Build wall, s | Peak RSS, MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clustered 999K | 16.132 | 443.550 | 2.010 | 448.324 | 4,086 |
| Uniform 1M | 16.523 | 523.574 | 2.118 | 528.688 | 4,109 |

The clustered graph was copied at 999,000 rows. One copy grew by 1,000
in a single commit; the other had 100 commits, each replacing ten even
IDs and deleting ten odd IDs. Each started with an ordinary mapped
open and saved once at the end. Commit includes generating the changes.
Refresh includes opening the new snapshot and updating the graph.
The edits row gives p50 / p95 / p99 over 100 steps. RSS covers the
whole process.

| Operation | Steps | Commit, ms | Refresh, ms | Save, s | Peak RSS, MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| Growth | 1 | 24.895 | 901.365 | 1.916 | 4,024 |
| Edits | 100 | 6.328 / 10.818 / 16.097 | 7.407 / 9.182 / 11.276 | 1.916 | 4,025 |

Growth reused all 999,000 existing vectors. The first edit reused
998,980 and the last reused 997,990. The first edit copied
the mapped graph into owned memory. Its refresh took
**399.018 ms**. Both copies reached the one-million-slot cap.
The edited graph holds 998,000 live and 2,000 retired slots. Neither
trial forced a rebuild.

| Corpus | Live | Segments | Index bytes | Graph bytes | Sidecar bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clustered 1M | 1,000,000 | 101 | 895,369,661 | 419,930,006 | 461,930,045 |
| Edited 998K | 998,000 | 200 | 895,388,869 | 419,930,243 | 461,846,282 |
| Uniform 1M | 1,000,000 | 100 | 895,369,570 | 421,003,037 | 463,003,076 |
| Uniform 131K | 131,072 | 14 | 117,358,264 | 54,971,368 | 60,476,431 |

The index counts `CURRENT` and referenced segments. The sidecar includes
the graph, a table of IDs and coordinate digests, and a checksum. The
sign table exists only in memory. With five neighbors, even the maximum
graph charge fits within 1 GiB for these IDs and dimensions. Higher
degrees or longer IDs can prevent saving or leave too little room for
signs.
The serialized graph itself must fit 512 MiB.

### At the slot limit

**Leave free slots if the graph will change.** On separate copies of the
clustered indexes we added one new vector, then deleted an old one.
The live count returned to its original value. With a full graph the
insertion needed one more physical slot, forcing a synchronous rebuild
from the surviving vectors.

| Initial slots | Final slots | Sync wall, s | Peak RSS, MiB | Overlap / 10 |
| --- | ---: | ---: | ---: | ---: |
| 999,000 | 999,001 | 11.442 | 4,063 | 10 |
| 1,000,000 | 1,000,000 | 445.461 | 4,220 | 10 |

These are single warmed-file CLI runs at `4e8f032`. They include opening,
loading, ordinary synchronization, graph maintenance and saving. The
first index had room for one retired slot. The second needed to reclaim
it before inserting. Overlap compares a subsequent 1% bucket query with
exact search for the new vector. Both searches ranked it first with
score 1. A second sync in each case reported every vector unchanged
and reproduced the saved bytes.

Between the two writes on the full index, a separate sync with 1,000,001
live vectors failed with `Limit` and left the previous sidecar intact.
The typed index had already accepted the extra row. A graph cannot
cover that many live vectors for one field and model.

## Checks and limits

- Linux x86-64 and ARM64 (QEMU Cortex-A53) synchronized identical
  copies of a saved graph after ten replacements and ten deletions.
  Both wrote byte-identical sidecars. Incremental refresh on the
  same edits produced the same graph bytes and ID/digest pairs,
  with 18 table entries in different positions. Four queries
  on the 32,778-slot graph covered both sign screening and selective
  scoring. All four pages and scores agreed across architectures
  and with exact search.
- A separate reader regenerated 1,202,331,648 quantized coordinates from
  the seeds and checked them against the saved graphs. It also checked
  live IDs, link bounds, graph checksums and 36 exact top tens.
- An independent JavaScript scan regenerated the vectors without reading
  either the index or the graph. It rounded each document coordinate to
  I8, decoded it at its original scale, normalized both vectors and summed
  cosine terms in dimension order. Across 347,327,017 eligible query and
  row pairs, the scan reproduced all 1,200 ordered exact pages. The
  digests computed with Blood's BLAKE3 also matched all 12,000 binary64
  scores.
- On 100,000 vectors with **48 dimensions**, all 276 non-timing
  comparisons with [0.8](ann-08.md) agreed. The 24 adaptive settings
  achieved 0.986–0.999 recall, with a worst page of eight and no
  exact fallbacks. These graphs do not use sign screening.
- On 100,000 clustered vectors with **256 dimensions** and 12 neighbors,
  the adaptive graph recovered 1,000 of 1,000 exact I8 neighbors and
  990 of 1,000 exact F64 neighbors. The worst pages matched
  10 and 9 neighbors, respectively. Matching the I8 reference still
  leaves the effect of quantization.

## Reproduce

Use the [scale commands](../ann-benchmark.md#reuse-a-million-vector-fixture)
with `bench_bin` set to the absolute path of `bin/bench-static` from
[bench.nix](../../bench.nix). Run the uniform sequence again with
131,072 rows for the smaller control. Use `52f56f8`
for the 0.8 engine with the scale driver and `41f07ed` for the main
0.9 reader and construction study. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ann-09.json) record
full commits, SHA-256 hashes, options, raw process costs, query summaries
and ordered page digests. Growth, edits and another 3,600-page
confirmation used `26232d7`. Replays with `4e8f032`, `380add5` and
`3a56897` also matched all 3,600 ordered pages and scores. Those three
revisions changed only read-ahead and its tests.

Use 0.9 to compute exact results and the receipt before the reader
trials. Run the 0.8 binary with `--ann-scale search DIR` against the
same files for `baseline`. The three 0.9 modes are `search`, `owned`
and `reopen`; only `reopen` reads the receipt from stdin. Rotate the
four modes as shown in `mode_order`. Each reader runs fixed 100,
adaptive 100 and fixed 1,000 for each filter, starting unfiltered.
For every run keep all 100 queries, including the first. Report the
median of the three per-process nearest-rank percentiles. The exact
reference has one process per corpus. The queries repeat across
processes; these are short series on a shared machine.

The Intel Core Ultra 7 356H host ran x86-64 Linux 7.3.8 with Btrfs.
Timed processes ran on CPU 10 with a 6,471,680 KiB address-space limit.
All use Blood 0.0.23, static musl, generic CPU, `--release --opt 3`
and LTO off. The shared cgroup recorded 287 pages swapped in and 230 swapped out across these measurements.
Its longest full memory stall fraction was 0.883% of a process interval.
These counters include other work.

Across the 48 retained reader processes, the cgroup recorded
150 pages swapped in and 0 swapped out. Full
memory stalls took at most 0.883% of any reader interval. The two
graph builds each used more than 99% of one CPU on average. Full
memory stalls accounted for 0.011% and 0.028% of their respective
wall times.

We repeated all 12 clustered 1M reader processes after one interval
recorded 5.297% full memory stalls in the shared cgroup. The replacement
used the same files, CPU and order, with one lock for the entire series.
Every ordered page and score matched. The first series had median sync
times of 8.329 s for 0.8 mapped, 5.418 s for 0.9 mapped, 5.367 s for 0.9
owned and 0.893 s with a receipt. The data keep those times and counters
separately in `excluded_readers`. They are excluded from the tables
and resource totals.

### Reproduce the capacity check

Insert this block in the [fixture example](../ann-benchmark.md#reuse-a-million-vector-fixture)
immediately after `run grow`, inside its subshell. Set `th` to the
absolute path of `bin/th` from `nix-build default.nix --no-out-link`.
Use the default million rows to exercise overflow and rebuilding.
With `total=33768` you can check the same edits and queries without
reaching the limit. The commands require `jq`, `sha256sum` and GNU `cp`.

```sh
for from in base full; do
  copy=$scratch/capacity-$from
  cp -a --reflink=auto "$scratch/$from" "$copy"
  idx=$copy/index
  graph=$copy/graph.ann
  "$th" schema "$idx" > "$copy/schema"
  jq -nc '{field: "dense", model: "synthetic/v1",
           values: ([1] + [range(383) | 0])}' > "$copy/vector"
  jq -c --slurpfile vector "$copy/vector" '{
    schema: ., storage: "I8", documents: [{
      id: "d01000000", fields: [{name: "bucket", value: {I64: {value: 0}}}],
      embeddings: $vector
    }]
  }' "$copy/schema" | "$th" commit-vectors "$idx"
  if [ "$from" = full ] && [ "$total" -eq 1000000 ]; then
    sha256sum "$graph" > "$copy/before"
    if "$th" sync-ann "$idx" "$graph" 2>"$copy/error"; then exit 1; fi
    grep -Fx 'th: size limit exceeded' "$copy/error"
    sha256sum -c "$copy/before"
  fi
  jq -c '{schema: ., storage: "I8", deletes: ["d00000000"]}' "$copy/schema" |
    "$th" commit-vectors "$idx"
  "$th" sync-ann "$idx" "$graph"
  sha256sum "$graph" > "$copy/after"
  "$th" sync-ann "$idx" "$graph"
  sha256sum -c "$copy/after"

  jq -c '{embedding: ., k: 10, ranges: [{name: "bucket", low: 0, high: 0}]}' \
    "$copy/vector" > "$copy/query"
  "$th" knn "$idx" < "$copy/query" > "$copy/exact"
  jq -c '{query: .}' "$copy/query" | "$th" ann-knn "$idx" "$graph" > "$copy/ann"
  jq -es '.[0].hits == .[1].hits and (.[0].hits | length) == 10 and
          .[0].hits[0] == {id: "d01000000", score: 1} and
          .[0].total == .[1].filtered_slots and .[1].exact_fallback == false' \
    "$copy/exact" "$copy/ann"
done
```

The first successful sync in each case reports one upsert and one
deletion. At capacity that operation can take several minutes. The
next sync reports only unchanged vectors and reproduces the saved
bytes. The last check compares the entire filtered page, including scores.
