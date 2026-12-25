# Synthetic search measurements

The native [benchmark](../bench/main.blood) builds one in-memory segment.
Each document has a two-word title and a four-word body with a distinct
`componentN` token. Every tenth title contains `migration`; the others contain
`release`. These short records isolate changes in search cost. Long
transcripts, a larger vocabulary and skewed term frequencies need separate runs.

```sh
blood build --release --opt 3 measure.main -o ./bench-th
./bench-th 10000
./bench-th 100000
```

Blood 0.0.19 on Linux x86-64, in a rootless container limited to two CPUs
and 4 GiB. One thread, one warm-up per query, then 101 timed searches of the
same snapshot. Every search returns up to 100 hits and an exact total.
Each sample times `search`, including query planning and collecting the page.
Parsing the input string, building the index and printing results are outside
the timed region. The benchmark checks each total, ID and score against the warm-up.
The independent oracle covers correctness separately.

## 2026-12-24 run

Times in microseconds. The two median columns show the effect of increasing
the corpus size tenfold. Tail latencies and totals refer to 100,000 documents.

| Query | 10k p50 | 100k p50 | 100k p95 | 100k p99 | Matches |
|---|---:|---:|---:|---:|---:|
| `component42` | 0.93 | 0.74 | 0.83 | 1.05 | 1 |
| `migration` | 53 | 276 | 287 | 291 | 10,000 |
| `review` | 207 | 3,786 | 3,935 | 3,979 | 100,000 |
| `migration release` | 259 | 6,151 | 6,374 | 6,459 | 100,000 |
| `body:"check database"` | 693 | 13,361 | 13,674 | 13,788 | 100,000 |
| `migr*` | 66 | 848 | 970 | 1,102 | 10,000 |
| `migart~*` | 92 | 1,589 | 1,721 | 1,825 | 10,000 |

Building took 25.6 ms and 225.7 ms respectively, after generating the batch.
The data areas occupied 1,838,101 and 18,668,859 bytes. These counts exclude
dictionary and row metadata, allocator overhead and temporary allocations.

The rare term takes a direct path through one posting list. A phrase matching
every row still decodes two full position lists. Its 13.4 ms median makes
position decoding and intersection good candidates for the next profiling
pass. The small differences for the rare term are within the noise of a
single run. These figures say nothing about cold file opening, durable writes,
end-to-end picker latency or relative speed against Tantivy.
