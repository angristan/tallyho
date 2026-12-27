# Tallyho and native Tantivy at two million documents

Tallyho opened a 40-segment index in **1.210 ms**, returned the 20 best
matches for `w0` in **80.6 µs** without counting, and peaked at **38.0 MiB**
while running all eight queries. The previous [ordered reader](ordered.md)
measured 13.152 ms, 5,482 µs and 88.1 MiB on the same synthetic workload.
The new reader uses [mapped lengths and checked metadata pages](../flat.md#paged-directory).
For very frequent terms, [impact lists](../impact.md) let it rank a
bounded set of candidates exactly.

Native Tantivy still opened faster, used less reader memory and won on
rare terms. Tallyho was faster on the common term and both phrases.
These results cover ordered IDs and one text field. For other workloads,
see [multi-field storage](../packed.md), [vector retrieval](ann.md) and
[relevance on public collections](../relevance.md#measured-quality).

## How consistently did the reader meet the targets?

Each trial built a fresh index. The timing is the first open in a new
process after ingestion. The query column is the warm p50 of 11 searches
with a limit of 20, no count and `tantivy_norms: true`. Peak RSS covers
the complete main reader process, including both collectors.

| 2M trial | Open (ms) | Common term (µs) | Reader peak (KiB) |
| --- | ---: | ---: | ---: |
| 1 | 1.396 | 82.789 | 38,916 |
| 2 | 1.210 | 79.547 | 38,708 |
| 3 | 1.191 | 80.563 | 38,868 |
| Target | <2 | <500 | <46,080 |

All three runs met all three targets. These are warm-filesystem measurements.
Other openings can exceed 2 ms, especially after edits or with a cold cache.

## Indexing and opening

Medians of [five trials](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/scale/native.json) on 100k short and 2k long
documents, and [three trials](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/scale/scale.json) on 2M short documents.
The first two profiles committed once. The 2M writers committed every
50,000 documents. The inputs contained 2,464,585, 2,068,529 and 49,230,888
tokens respectively. The long bodies use the general layout.

| Metric | 100k Tallyho | 100k Tantivy | 2k Tallyho | 2k Tantivy | 2M Tallyho | 2M Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Writer wall time (ms) | 413.13 | 402.90 | 256.71 | 193.33 | 6,104.49 | 9,095.79 |
| Open (ms) | 0.198 | 0.232 | 1.238 | 0.244 | 1.210 | 0.419 |
| Open + first rare term (ms) | 0.251 | 0.302 | 1.272 | 0.288 | 1.677 | 1.006 |
| Logical bytes | 12,201,526 | 13,600,863 | 8,357,456 | 9,745,248 | 245,616,592 | 265,160,768 |
| Segments | 2 | 1 | 1 | 1 | 40 | 5 |
| Writer peak RSS (KiB) | 143,876 | 69,748 | 60,448 | 41,904 | 77,524 | 118,080 |
| Reader peak RSS (KiB) | 11,536 | 14,764 | 11,540 | 14,060 | 38,868 | 33,920 |

Writer time includes startup, decoding, commits and shutdown. Tantivy
waits for its background merges. Tallyho leaves explicit compaction to
the application. Adding a full Tallyho rewrite to each 2M writer time
gives a median **13.40 s**. Open + first rare term sums the two intervals
within each trial before taking the median. That first search includes
the count.

## Search on an open reader

Each cell gives the median of per-trial warm p50s, in **microseconds**.
There were 51 repetitions at 100k and 2k, 11 at 2M. The driver timed the
first call separately and ran exact count before top-k. At 2M the p95
and p99 both select the slowest repetition. For example, the common term
without a count had median p95s of 87.8 µs and 274.9 µs respectively.

| Count and top 20 | 100k Tallyho | 100k Tantivy | 2k Tallyho | 2k Tantivy | 2M Tallyho | 2M Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rare term | 6.39 | 4.20 | 1.82 | 1.01 | 87.09 | 56.38 |
| Common term | 9.57 | 215.57 | 28.27 | 6.30 | 80.54 | 4,110 |
| Rare OR | 18.28 | 14.78 | 4.13 | 3.68 | 323 | 284 |
| Common OR | 1,160 | 800 | 91.64 | 22.69 | 22,496 | 16,007 |
| Fuzzy prefix | 108 | 134 | 7.29 | 7.25 | 1,986 | 2,437 |
| `database migration` | 245 | 627 | 13.39 | 14.14 | 4,673 | 11,692 |
| `w0 w1` | 3,236 | 6,712 | 1,886 | 1,963 | 61,980 | 132,221 |
| Miss | 0.730 | 0.334 | 0.565 | 0.302 | 4.08 | 0.982 |

| Top 20 without a count | 100k Tallyho | 100k Tantivy | 2k Tallyho | 2k Tantivy | 2M Tallyho | 2M Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rare term | 6.21 | 3.88 | 1.79 | 1.03 | 85.01 | 47.76 |
| Common term | 9.56 | 33.13 | 28.11 | 5.30 | 80.56 | 258 |
| Rare OR | 18.27 | 34.62 | 4.04 | 3.51 | 317 | 495 |
| Common OR | 1,162 | 2,064 | 93.49 | 52.73 | 22,424 | 38,548 |
| Fuzzy prefix | 108 | 109 | 7.28 | 6.72 | 2,004 | 2,025 |
| `database migration` | 246 | 621 | 13.44 | 13.97 | 4,731 | 11,545 |
| `w0 w1` | 3,237 | 6,697 | 1,876 | 1,958 | 62,056 | 132,072 |
| Miss | 0.728 | 0.306 | 0.543 | 0.280 | 3.86 | 0.723 |

The rare term is `quasar`; rare OR adds `nebula` and `pulsar`.
Common OR uses `w0` through `w3`. `migart` matches two terms within
one prefix edit. Both phrases require adjacency. The impact optimization
applies to eligible single-term queries, with a combined offset and limit
of at most 32. The exact count then comes from document frequencies.
A dense union still has to combine postings.

The [driver](../../tests/tantivy.py) measures planning and stable ID
materialization in Tallyho. It times the Rust `Searcher::search` call
in Tantivy, excluding query construction and conversion of result
addresses to stored IDs. No Python binding is in either timed search.

## Ranking and ties

Every trial included short and long 256-document controls with complete
membership checks. The larger cases checked totals, page size, unique
eligible IDs and descending finite scores. Tallyho returned identical
pages, including scores, with and without counts. Across the two engines
there were **zero strict reversals** in all 256 exact-page comparisons,
including the controls. At 100k and 2k all nonempty exact pages shared
all 20 IDs. The largest absolute score difference there was below 0.00000165.

At 2M, **16 of 21 nonempty exact pages differed in membership**. Both
engines rescored the union of each pair of pages outside the timer.
All 360 entries present on only one page tied with the last result in
both engines. There were 1,917 strictly ordered shared pairs, with ties
excluded. The maximum absolute score difference, including the rescored
IDs, was below 0.00000090.

| Query | Matches at 2M | Shared IDs out of 20, by trial |
| --- | ---: | --- |
| Rare term | 20,619 | 0, 0, 9 |
| Common term | 1,936,873 | 20, 20, 19 |
| Rare OR | 52,458 | 18, 19, 19 |
| Common OR | 1,997,010 | 20, 20, 20 |
| Fuzzy prefix | 753,247 | 0, 0, 0 |
| `database migration` | 181,819 | 0, 0, 0 |
| `w0 w1` | 465,160 | 19, 19, 18 |

Two valid pages can have no IDs in common. Avoid carrying a pagination
cursor across engines. This comparison would miss a better result that
both engines omitted.

## Memory and point reads

Five fresh processes per trial isolated each profile. The table shows
medians over 15 processes per cell at 2M. A query profile runs each
collector twice and checks the page against the main run. The profiles
recorded one major fault in Tallyho and four in Tantivy. Process RSS
includes mapped pages and a launcher floor near 11 MiB.

| 2M profile | Tallyho peak KiB | Tantivy peak KiB | Tallyho minor faults | Tantivy minor faults |
| --- | ---: | ---: | ---: | ---: |
| Open only | 11,540 | 11,540 | 313 | 276 |
| Rare term | 14,240 | 12,420 | 363 | 476 |
| Common OR | 35,216 | 17,728 | 693 | 565 |
| `w0 w1` | 28,196 | 22,384 | 710 | 635 |

Each point-read sequence ran once to warm up, then once under the timer.
The median times below include lookup, decoding, ID checks and CRC32.
Tallyho uses `get`. Tantivy searches for the raw ID and fetches the
stored document. Both produced identical checksums and byte counts.

| Corpus | Reads | Sequential µs, Tallyho / Tantivy | Random µs, Tallyho / Tantivy |
| --- | ---: | ---: | ---: |
| 100k short | 1,000 | 1.131 / 0.991 | 1.135 / 6.603 |
| 2k long | 1,000 | 5.706 / 3.160 | 5.800 / 7.316 |
| 2M short | 512 | 1.091 / 1.293 | 1.593 / 6.127 |

The new metadata checks have a cost. In the previous 2M study, Tallyho's
sequential and random reads averaged 0.393 and 0.540 µs per record at
the median. These separate trials also differed in host load.

## Compaction, edits and filesystem

The 2M full rewrite took a median 7.29 s and peaked at 214,864 KiB. It
reduced 40 segments to 23, lowered logical bytes from 245,616,592 to
236,819,013 and reopened in 0.903 ms. Each trial verified the index before
and after compaction and compared all pages, scores and exact totals.

In a [separate check](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/scale/filesystems.json) on logical CPU 2, the
writer built another 2M index on disk and copied it to tmpfs. Each
filesystem had five open-only processes and five main reader processes.
All 16 query pages from each main run matched the previous ordered
reader's reference, including scores.

| Filesystem | Open only (ms) | Main reader open (ms) | Main peak (KiB) | Common term top-20 (µs) |
| --- | ---: | ---: | ---: | ---: |
| tmpfs | 1.448 | 1.246 | 38,928 | 88.04 |
| Disk-backed | 1.314 | 1.286 | 38,324 | 86.17 |

On separate disk-backed copies, one batch replaced IDs 0–499 with
`changed quasar`, added `d30210001` with `added`, removed IDs 510–1009
and deleted the absent ID `never`. Each reader used its own writer's
index. All pages, scores and totals agreed after the edit and after both
rewrites. The table gives medians of seven open-only processes per cell.

| 1,999,501 live documents | Segments | Ordered open (ms) | Current open (ms) | Ordered peak KiB | Current peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| After edits | 41 | 16.587 | 1.793 | 57,256 | 12,416 |
| After full rewrite | 23 | 13.148 | 2.058 | 53,652 | 13,752 |

## Reproduce

Measured 25 December 2026 on Linux x86-64, Intel Core Ultra 7 356H,
with an 8 GiB cgroup memory limit. The primary trials used logical CPU 1
and a private tmpfs. No OS cache flush was attempted. Other jobs shared
the host. The fixed order (Tallyho first), CPU frequency, filesystem and
memory pressure can influence the timings.

The engine source is `c995703737fdc4673e71e21b65613960529ff4be`.
Blood 0.0.19 (`f147a5ac`, store `c0ae8ad1`) used `--release --opt 3`.
Two clean builds produced
identical executables. The Nix CLI matched. The [native comparator](../../tests/native-tantivy/README.md)
used Tantivy 0.26.2, rustc 1.97.1, Cargo release optimization level 3,
bundled zstd 1.5.7, one indexing thread and a 128,000,000-byte budget.

| Executable | SHA-256 |
| --- | --- |
| `th` | `86d1ba992c020865d00cbbc81b6b4a0e17ab0b50dcc31eff68c7a272c142c402` |
| `bench-th` | `948fa59dd29ebf53f905798450025c7964b3e8b5cd807ee7377b20a78068a69b` |
| Native Tantivy | `6e2725758f27c056c7f5cc32f86a6c9972c8edf5b267fab30406eef4a7f7c40e` |

Follow the [workspace setup](../benchmark.md#prepare-the-workspace) and
build the native comparator. Choose another CPU if needed. The linked
JSON files contain the unrounded reports in trial order. The 2M runs
also include a streamed 2k control excluded from the tables.

```sh
set -eu
export RAYON_NUM_THREADS=1
tv=./tests/native-tantivy/target/release/native-tantivy
run() {
  taskset -c 1 python3 -ISB tests/tantivy.py ./th ./bench-th --native "$tv" \
    --tantivy-norms --limit 20 --long 2000 --reader-profiles 5 --compact "$@"
}
for i in 1 2 3 4 5; do
  run --short 100000 --repeats 51 --gets 1000 > "native-$i.json"
done
for i in 1 2 3; do
  run --short 2000000 --repeats 11 --gets 512 --batch-size 50000 > "scale-$i.json"
done
```

For the filesystem and edit checks, keep the short corpus from
`corpus(path, 2000000, 24, 50000)` in the driver. Build a copy with
`bench-th --stream INDEX` from both the current source and the
[previous ordered build](ordered.md#reproduce). Verify each with
`th verify INDEX`. Send the same eight queries to `bench-th --json INDEX`
with 11 warm repetitions before edits and two after edits and compaction.
Use `{"queries":[],"repeats":1}` to isolate open. The disk-backed runs
include page faults and do not simulate cold storage.
