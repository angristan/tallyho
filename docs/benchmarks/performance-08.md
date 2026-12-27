# Search performance in Tallyho 0.8

On two million synthetic documents, Tallyho's static Linux build
returned the top 20 for a four-term OR in **12.65 ms**,
down from **42.88 ms**. An adjacent phrase fell from
**95.61 to 43.55 ms**. The rare term took **74.96 µs**.
These warm-reader medians exclude counting. With an exact count,
the rare term took **73.90 µs**. With no index pages resident, opening
the same files took **4.85 ms**. Opening plus the first rare-term
search with an exact count took **94.65 ms**.

Without a count, native Tantivy was faster on the rare term and misses.
Tallyho was faster on the frequent term, both phrases, the fuzzy
prefix and both OR queries. With an exact count, the rare term favored
Tallyho and the rare OR favored Tantivy. Query timing boundaries
[differ](#reproduce).

See [100,000 tickets](#multi-field-tickets) for the cross-field and
filter results, [cold reads](#cold-reads) for first-query costs and
[vector search](ann-08.md) for graph loading, recall and latency.
[Trial data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-08.json) include source revisions, executable
hashes, workload digests, queries, returned pages and resource measurements.

## Two million documents

The [one-field workload](../benchmark.md#replay-the-two-million-document-workload)
stores 49,230,888 tokens in 329,540,003 input bytes. A writer commits 40
batches of 50,000 documents. IDs increase within and across batches.
The tail of the vocabulary follows a power law. Some documents carry
rare keywords, a specific phrase or a similar spelling. The rare OR
uses `quasar`, `nebula` and `pulsar`; the common OR uses `w0` through
`w3`. `migart` matches `migration` and `migratory` with one transposition.

### Top 20

Warm times in **microseconds**. Each cell takes the median of the
p50s from seven fresh readers. Each reader measured 11 repetitions per
query and collector after a first call excluded from the p50. Each
query ran with a count, then without. The two tables separate those
collectors. Matches show the expected population even when the caller
skips the count.

| Query | Matches | 0.7 glibc | 0.8 glibc | 0.7 musl | 0.8 musl | Tantivy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `quasar` | 20,619 | 161.51 | 71.77 | 169.64 | 74.96 | 62.76 |
| `w0` | 1,936,873 | 162.17 | 162.15 | 162.47 | 162.35 | 368.41 |
| Rare OR | 52,458 | 565.22 | 454.71 | 602.51 | 499.54 | 672.64 |
| Common OR | 1,997,010 | 40,204.72 | 12,539.07 | 42,875.06 | 12,647.41 | 53,339.46 |
| `migart` prefix | 753,247 | 2,004.21 | 2,009.72 | 2,010.70 | 2,033.08 | 2,883.79 |
| `database migration` | 181,819 | 7,561.90 | 6,383.94 | 11,827.89 | 7,840.41 | 15,078.94 |
| `w0 w1` | 465,160 | 87,713.38 | 38,219.54 | 95,614.18 | 43,551.35 | 181,952.78 |
| `absent` | 0 | 5.94 | 5.96 | 6.20 | 6.14 | 0.88 |

### Top 20 with an exact count

| Query | 0.7 glibc, µs | 0.8 glibc, µs | 0.7 musl, µs | 0.8 musl, µs | Tantivy, µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| `quasar` | 160.53 | 70.42 | 168.54 | 73.90 | 76.89 |
| `w0` | 162.70 | 163.13 | 162.60 | 162.65 | 5,512.09 |
| Rare OR | 560.84 | 453.55 | 600.33 | 489.68 | 361.92 |
| Common OR | 40,528.83 | 12,468.39 | 42,892.22 | 12,529.77 | 21,276.62 |
| `migart` prefix | 2,012.33 | 2,012.95 | 2,042.85 | 2,044.32 | 3,446.17 |
| `database migration` | 7,604.40 | 6,391.97 | 11,835.86 | 7,855.38 | 15,278.69 |
| `w0 w1` | 87,708.15 | 38,246.32 | 95,685.54 | 43,561.18 | 182,748.91 |
| `absent` | 6.00 | 5.98 | 6.23 | 6.20 | 1.04 |

[Ordered scoring](../../tallyho/ordered_search.blood) can compare
segment order and row numbers until it knows the winners. It checks
posting blocks, reuses term-frequency factors across rows and collects
competitive scores in groups. A sparse term that occurs once per
matching document can use the unit-frequency path. Frequent adjacent
terms can use [position masks](../phrases.md). Updated, overlapping
or differently sorted data can take other [execution paths](../execution.md).
The single frequent term stayed near 162 µs. The static fuzzy-prefix
median rose from 2.01 to 2.03 ms.

### Indexing

Each row gives medians across three builds, plus the full writer range.
Wall time includes process startup, JSON decoding, indexing, all
commits and shutdown. Opening is the first reader after each build.
Peak resident memory (RSS) includes mapped pages touched and a floor
from the small launcher. Index size sums
logical file lengths. Segment counts appear in trial order. All 12
Tallyho builds produced the same 245,616,592-byte index and the same
SHA-256 over sorted filenames, a NUL after each name, and file contents
(excluding `LOCK`).

| Build | Write, s | Range, s | Open, ms | Writer RSS, KiB | Reader RSS, KiB | Index, bytes | Segments |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0.7 glibc | 6.629 | 6.619–6.651 | 1.371 | 76,540 | 39,296 | 245,616,592 | 40, 40, 40 |
| 0.8 glibc | 6.599 | 6.585–6.682 | 1.447 | 76,732 | 39,984 | 245,616,592 | 40, 40, 40 |
| 0.7 musl | 8.353 | 8.281–8.365 | 1.548 | 58,080 | 37,160 | 245,616,592 | 40, 40, 40 |
| 0.8 musl | 8.329 | 8.287–8.358 | 1.625 | 58,480 | 37,752 | 245,616,592 | 40, 40, 40 |
| Tantivy | 13.378 | 13.350–13.404 | 0.534 | 119,408 | 51,584 | 265,161,674 | 5, 5, 5 |

Writer times overlapped across versions. We saw a wider spread
earlier in development. On `22b48e4` the glibc writer took 6.65–21.04 s
and the rare top-20 query took 72.84–226.06 µs in the readers run just
after writing. The 0.7 glibc runs also varied (6.56–16.04 s and
162.64–492.89 µs). The JSON keeps those measurements under `development`,
outside the tables. The cause is uncertain.

We repeated the comparison on the final engine, then ran seven more
fresh readers per build. Here are the ranges of top-20 p50s from both
series. `quasar` uses **µs**; both common queries use **ms**.

| Query | Reader | After write, 3 runs | Separate, 7 runs |
| --- | --- | ---: | ---: |
| `quasar` | 0.7 glibc | 162.60–163.72 | 161.20–162.29 |
| `quasar` | 0.8 glibc | 72.86–73.92 | 70.87–72.92 |
| `quasar` | 0.7 musl | 171.43–182.51 | 169.44–170.41 |
| `quasar` | 0.8 musl | 75.92–76.09 | 74.41–77.43 |
| `quasar` | Tantivy | 62.70–64.85 | 61.99–68.00 |
| Common OR | 0.7 glibc | 38.51–40.90 | 38.51–40.90 |
| Common OR | 0.8 glibc | 12.32–12.56 | 12.37–12.62 |
| Common OR | 0.7 musl | 41.38–43.02 | 40.75–43.33 |
| Common OR | 0.8 musl | 12.56–12.68 | 12.41–12.82 |
| Common OR | Tantivy | 53.09–53.38 | 52.91–53.51 |
| `w0 w1` | 0.7 glibc | 87.54–87.83 | 87.56–87.75 |
| `w0 w1` | 0.8 glibc | 38.13–38.55 | 38.10–38.25 |
| `w0 w1` | 0.7 musl | 95.94–96.13 | 95.47–96.22 |
| `w0 w1` | 0.8 musl | 43.39–44.02 | 43.29–43.87 |
| `w0 w1` | Tantivy | 181.59–182.40 | 181.32–182.62 |

## Multi-field tickets

The [second fixture](../../tests/native-tantivy/README.md#multi-field-ticket-replay)
adds variable-length titles, two raw tags and an integer timestamp to
a searchable body. Each body includes a unique ticket number. Both
writers store all fields, taking ten commits of 10,000 tickets and
58,929,024 input bytes. Text, tags and timestamps are synthetic.
The timestamp increases with ID; tag and search-term frequencies
follow fixed cycles. This makes the fixture reproducible and relatively
compressible.

The OR combines `title:deploy` with `body:timeout`. Both tags means
`repo=db` and `owner=a`; the range is `50000..99999`, inclusive. The
last row intersects the OR with all three filters. Filters add zero
score. The phrase uses the body field. Each reader took 21 measurements
per query and collector after the first call.

### Ticket results without a count

| Query | Matches | 0.7 glibc, µs | 0.8 glibc, µs | 0.7 musl, µs | 0.8 musl, µs | Tantivy, µs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Title: `deploy` | 20,000 | 668.70 | 51.33 | 678.51 | 52.54 | 47.46 |
| Body: `timeout` | 14,286 | 478.05 | 40.47 | 486.34 | 42.13 | 32.49 |
| `database migration` | 9,091 | 1,831.37 | 576.07 | 1,879.80 | 718.13 | 1,357.02 |
| Title OR body | 31,428 | 1,261.55 | 165.41 | 1,297.96 | 202.32 | 298.45 |
| Both tags | 16,666 | 3,030.83 | 26.16 | 3,959.51 | 26.86 | 349.35 |
| Time range | 50,000 | 1,369.61 | 14.28 | 2,271.12 | 14.96 | 317.84 |
| OR + tags + time | 2,620 | 4,169.98 | 177.05 | 5,119.63 | 211.48 | 478.86 |

### Ticket results with an exact count

| Query | 0.7 glibc, µs | 0.8 glibc, µs | 0.7 musl, µs | 0.8 musl, µs | Tantivy, µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Title: `deploy` | 668.09 | 51.35 | 678.01 | 52.46 | 61.65 |
| Body: `timeout` | 477.72 | 40.53 | 486.31 | 42.20 | 49.25 |
| `database migration` | 1,830.34 | 578.98 | 1,909.83 | 724.62 | 1,368.41 |
| Title OR body | 1,287.15 | 165.76 | 1,323.67 | 202.47 | 177.14 |
| Both tags | 3,024.59 | 26.17 | 3,959.38 | 26.89 | 359.00 |
| Time range | 1,369.25 | 14.28 | 2,261.39 | 14.97 | 351.27 |
| OR + tags + time | 4,178.06 | 176.96 | 5,116.66 | 212.47 | 479.79 |

The [table scorer](../../tallyho/ordered_table.blood) looks up field
lengths separately for each clause. It sums scores for matching rows,
intersects the union with the filters and resolves IDs for the returned
page. With only filters, [bitmap scans](../../tallyho/filters.blood)
can count whole words and stop collecting after the page fills.

The combined query fell from 5.12 to 0.21 ms in the static build.
Tantivy remained faster for the two individual terms without a count.
With a count, Tantivy took 177.14 µs for the cross-field OR and
static Tallyho took 202.47 µs. The tag and time filters are especially
cheap on these ordered, all-live segments.

### Ticket indexing

| Build | Write, s | Range, s | Open, ms | Writer RSS, KiB | Reader RSS, KiB | Index, bytes | Segments |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0.7 glibc | 1.099 | 1.088–1.106 | 3.353 | 36,804 | 21,852 | 20,770,289 | 10, 10, 10 |
| 0.8 glibc | 1.119 | 1.108–1.123 | 3.516 | 37,048 | 21,172 | 20,547,977 | 10, 10, 10 |
| 0.7 musl | 1.479 | 1.468–1.482 | 3.681 | 30,808 | 19,352 | 20,770,289 | 10, 10, 10 |
| 0.8 musl | 1.497 | 1.494–1.505 | 3.761 | 30,948 | 19,212 | 20,547,977 | 10, 10, 10 |
| Tantivy | 1.353 | 1.352–1.357 | 0.387 | 72,716 | 19,672 | 27,362,018 | 3, 3, 3 |

The [position dictionary](../blocks.md#position-dictionaries) stores
repeated position sequences once per qualifying block. It saved 222,312
bytes (1.1%) on the tickets. Median writer time rose 19 ms with glibc
and 18 ms with musl. Tantivy's writer was faster than static Tallyho
on this workload. With glibc, Tallyho built the smaller index faster.
For 0.7 files, [upgrade every client before writing](../compatibility.md).
Opening old files leaves them unchanged. Compact or rebuild to repack.

## Cold reads

These tests use fresh x86-64 processes and **private Btrfs copies**.
Every page of every index file had to be resident for the warm trials,
and every page absent for the cold trials, checked twice with `mincore`
immediately before launch. The harness read the files to warm them and
used `fsync` after copying and per-file `POSIX_FADV_DONTNEED` for
eviction. We left the system-wide cache alone. Executables, filesystem
metadata and device caches could stay warm.

Each cell gives the median of 12 trials. The open-only command uses
an empty query list. **First** times the first top-20 search with an
exact count (`quasar` or `title:deploy`) after a cold open. We added
that time to the same trial's opening time before taking the combined
median. Tantivy's timer stops before fetching stored IDs. Neither
timer includes process startup or JSON output. Faults and filesystem
input (`ru_inblock` divided by two for KiB) cover the entire cold
open-only process.

### Two million, file pages controlled

| Reader | Warm open, ms | Cold open, ms | First, ms | Cold open + first, ms | Major faults | Input, KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.7 glibc | 1.41 | 155.48 | 0.62 | 156.70 | 80.0 | 189,008.0 |
| 0.8 glibc | 1.48 | 4.62 | 90.28 | 94.83 | 0.0 | 5,504.0 |
| 0.7 musl | 1.58 | 155.57 | 0.63 | 157.06 | 80.0 | 189,008.0 |
| 0.8 musl | 1.70 | 4.85 | 89.93 | 94.65 | 0.0 | 5,504.0 |
| Tantivy | 0.59 | 33.92 | 9.13 | 43.95 | 30.0 | 32,876.0 |

### Tickets, file pages controlled

| Reader | Warm open, ms | Cold open, ms | First, ms | Cold open + first, ms | Major faults | Input, KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.7 glibc | 3.44 | 17.69 | 1.01 | 19.15 | 10.0 | 20,300.0 |
| 0.8 glibc | 3.53 | 6.28 | 13.61 | 20.05 | 0.0 | 7,760.0 |
| 0.7 musl | 3.68 | 17.96 | 1.02 | 19.59 | 10.0 | 20,300.0 |
| 0.8 musl | 3.91 | 6.43 | 13.57 | 20.34 | 0.0 | 7,760.0 |
| Tantivy | 0.40 | 11.57 | 0.14 | 12.09 | 18.0 | 9,152.0 |
| 0.8 musl on 0.7 | 3.82 | 6.74 | 13.62 | 20.36 | 0.0 | 7,760.0 |

[Bounded read-ahead](../../tallyho/storage.blood) requests the beginning
and end of the newest segments while their descriptors are open. Linux
can overlap those reads or ignore the hints. Some of the work moved
to the first query. Static Tallyho saved 62.41 ms on opening plus
the first counted search. Tantivy took 43.95 ms for those operations,
compared with 94.65 ms for static Tallyho. On tickets, Tallyho opened
the smaller index faster, but the combined time rose by 0.75 ms with
musl. Opening 0.7 tickets with the 0.8 reader gave a similar combined
time.

Across the 12 trials, cold opening plus the first one-field query
ranged from 91.81 to 99.69 ms with static 0.8 and from 92.93 to
104.51 ms with glibc. A median below 100 ms leaves little margin for
the first query on this host. With the file pages already resident,
opening and running that counted search took 1.98 ms with static 0.8.

## Ranking and ties

ID membership matched independent fixture scans on all 15 queries.
Across 0.7 and 0.8, both Tallyho collectors returned the same ordered
pages and scores. The score for every matching ID also agreed across
the two versions in the separate `visit_ranked` check. We compared
**5,407,186** query/ID pairs on the large fixture and
**144,091** on the tickets, counting each queried occurrence of
a document.

The two engines can break ties differently. For each of three native
Tantivy indexes per workload we compared the pages and re-scored their
union when membership differed. Of 45 counted page comparisons, 31
had different ID sets: 17 in the large fixture and 14 in the tickets.
Every differing ID tied at both engines' respective cutoffs. The
`quasar` pages had no IDs in common in any trial. That result reflects
how the engines choose among ties.

The next table goes beyond those pages. We enumerated every live
Tantivy match with its query scorer and joined scores to Tallyho
by stored ID. The shared-ID column uses actual counted pages, in
trial order. The remaining columns use **all matches on the first
index**. A strict pair has different scores in both engines. Reversals
count pairs that rank oppositely. The last column compares the first
20 IDs after sorting both full lists by descending score and then
ascending ID.

| Corpus | Query | Shared IDs | Strict pairs | Reversed | Max absolute score difference | Same page by ID tie-break |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 2M | `quasar` | 0, 0, 0 | 204,358,415 | 0 | 7.16e-07 | Yes |
| 2M | `w0` | 19, 19, 20 | 1,863,206,811,983 | 0 | 1.22e-07 | Yes |
| 2M | Rare OR | 19, 17, 18 | 1,358,127,688 | 0 | 1.77e-06 | Yes |
| 2M | Common OR | 20, 20, 20 | 1,993,629,157,448 | 6,274 | 5.66e-07 | Yes |
| 2M | `migart` prefix | 0, 0, 0 | 0 | 0 | 0 | Yes |
| 2M | `database migration` | 0, 0, 0 | 15,869,247,725 | 0 | 4.01e-07 | Yes |
| 2M | `w0 w1` | 17, 19, 19 | 104,729,062,519 | 0 | 8.72e-08 | Yes |
| 2M | `absent` | 0, 0, 0 | 0 | 0 | 0 | Yes |
| Tickets | Title: `deploy` | 0, 0, 0 | 171,424,745 | 0 | 2.04e-07 | Yes |
| Tickets | Body: `timeout` | 10, 16, 15 | 100,781,725 | 0 | 3.79e-07 | Yes |
| Tickets | `database migration` | 7, 9, 0 | 39,797,352 | 0 | 3.33e-07 | Yes |
| Tickets | Title OR body | 20, 20, 20 | 472,051,156 | 0 | 7.74e-07 | Yes |
| Tickets | Both tags | 0, 0, 0 | 0 | 0 | 0 | Yes |
| Tickets | Time range | 20, 0, 0 | 0 | 0 | 0 | Yes |
| Tickets | OR + tags + time | 20, 20, 20 | 3,279,188 | 0 | 5.71e-07 | Yes |

The four-term OR was the only query with strict reversals. Across
the three indexes the counts were 6,274, 6,270 and 6,281 among about
1.994 trillion strict pairs each. The largest opposite gap in Tantivy
scores was `3.5763e-7`. For example, Tallyho ranked `d00015662` ahead
of `d00274979` by about `7.06e-8`; Tantivy put them in the other order.
Tantivy's top-only collector also differed from its counted collector
on four scores for that query, by at most `2.3842e-7`, with the same
IDs. The [checker](../../tests/native-tantivy/README.md#check-every-matching-score)
allows up to four `f32` steps for that comparison.

After resolving ties by ID, the first 20 matched on **all three**
indexes in each workload. That agreement does not extend to every
score or every pair in the ranking.

The [native JSON slop control](../../tests/native_json_slop.py) also
matched 45 phrases with two predicates and 243 score and frequency
checks. Smaller controls covered all hits on 511 tickets and on two
256-document bodies of different lengths. These tests use lowercase
ASCII tokens. They do not measure analyzer differences on other text
or retrieval quality judged by people.

## Correctness and recovery

- Across ordered, updated and compacted indexes, 3,840 randomized queries
  returned 102,177 hits. Both Tallyho collectors agreed on IDs, order
  and scores across versions. Exact counts also agreed. The fixture
  included UTF-8 IDs, repeated terms, slop, exclusions, boosts, filters
  and pagination.
- The [passage replay](../passage-benchmark.md) used the development and
  held-out fixtures, short and long histories, lexical and LSA runs. All
  400 whole and 400 grouped rankings matched 0.7, including scores and
  citations: 1,982 hits per layout and 1,967 second matches.
- For each of three builds we checked 1,000 sequential and 1,000 random
  stored-ID lookups against native Tantivy. Body lengths and CRC32 over
  IDs and body bytes agreed for both schedules.
- [Stress tests](../stress.md) completed 500 rounds with 12,000 batches,
  8,000 concurrent reads and 501 compactions. Five forced interruptions
  recovered the expected generations. These tests cover process death
  with the kernel running.
- The static Linux CLIs exchanged indexes in both directions between
  x86-64 and emulated ARM64, including mixed generations and refusal
  by older readers.

## Build targets

These are stripped `th` executable sizes in bytes. Pass `--argstr opt s`
or `--argstr opt z` to the [Nix build](../compatibility.md#build-targets)
to favor a smaller binary. All latency tables used `3`.

| Linux architecture | `3` | `s` | `z` |
| --- | ---: | ---: | ---: |
| x86-64 | 5,553,104 | 4,623,376 | 3,682,320 |
| ARM64 | 4,573,736 | — | — |

The default x86-64 binary grew from 5,483,472 bytes in 0.7. All four
outputs had no runtime store references. The alternate x86-64 builds
passed insert, verification, phrase and two-field OR checks on 1,200
rows. We tested ARM64 under QEMU `cortex-a53`. Neither ARM64 hardware
nor a Mac was available for timing.

## Reproduce

| Local source | Revision |
| --- | --- |
| 0.7 | `5941c50e62c11a654d7ed8784cc47e24a078e61c` |
| 0.8 | `8f5424f1ea8027558cb77693fde1fb65b00b68a0` |
| Native comparator and score checker | `9fd7f94d895b41c32c6c03f2d36e9ad3f09fe08d` |

We ran the comparison processes serially on logical CPU 5 of a shared Intel
Core Ultra 7 356H, Linux x86-64, Btrfs, Python 3.14.10. Both Tallyho
versions used [Blood 0.0.23 via blood-nix 0.4.1](../../nix/blood.nix),
`--release --opt 3`, generic CPU and LTO off. The glibc and static musl
builds also differ in compiler and linker settings. The
[reference](../../tests/native-tantivy/README.md) used Rust 1.97.1 and
Tantivy 0.26.2 with the locked release build, one indexing thread, a
128,000,000-byte budget and automatic merges. Tallyho kept every
segment. Both writers take the same batches and commit once per line.

Tallyho uses `tantivy_norms`. Its query timer covers planning and
returning IDs. Tantivy constructs the query and collector before the
timer, then resolves stored IDs after it. Neither query timer includes
rendering result documents or writing JSON.

### Run the comparison drivers

Use the [native comparator instructions](../../tests/native-tantivy/README.md)
to put the release binaries on `PATH`. Start in the 0.8 repository
root with the 0.7 revision available locally. The commands below run
one comparison per build. They regenerate their inputs and the native
reference each time. Use a private working area with several GiB free.
Choose an available CPU in place of `5` if needed.

```bash
(
set -eu -o pipefail
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
mkdir "$work/old"
git archive 5941c50e62c11a654d7ed8784cc47e24a078e61c |
  tar -xf - -C "$work/old"
for version in 07 08; do
  src=$PWD
  if [ "$version" = 07 ]; then src="$work/old"; fi
  cli=$(nix-build --no-out-link "$src/default.nix")
  out=$(nix-build --no-out-link bench.nix --arg src "$src")
  for bin in bench-th bench-static; do
    taskset -c 5 python3 -ISB tests/tantivy.py "$cli/bin/th" "$out/bin/$bin" \
      --native native-tantivy --short 2000000 --long 200 --limit 20 \
      --repeats 11 --tantivy-norms --batch-size 50000 --gets 1000 \
      > "ordered-$version-$bin.json"
    taskset -c 5 python3 -ISB tests/multifield.py "$cli/bin/th" "$out/bin/$bin" \
      --native native-tantivy --size 100000 --batch-size 10000 \
      --limit 20 --repeats 21 > "multi-$version-$bin.json"
  done
done
)
```

### Repeat the schedule

For the tables we kept the files between runs. Generate each input
once as in the [full score check](../../tests/native-tantivy/README.md#check-every-matching-score).
Use the same `stream` and `queries` files for all builds. For each
workload, follow `trials[].order` in the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-08.json).
Use the [driver's `child` function](../../tests/tantivy.py) to time
each command with the input file opened on stdin. Give each writer
a fresh index directory and run its reader immediately afterward.

| Workload | Write with `stream` | Read with `queries` |
| --- | --- | --- |
| Tallyho, either | `bench-th --stream DIR` | `bench-th --json DIR` |
| Tantivy, ordered | `native-tantivy stream DIR` | `native-tantivy read DIR` |
| Tantivy, tickets | `native-tantivy multi-stream DIR` | `native-tantivy multi-read DIR` |

Substitute `bench-static` for musl. Then run the readers again in
`readers[].order`. `slot` selects one of the three writer trials,
starting at zero. For the one-field workload all four Tallyho readers
use the same 0.7 glibc files in that slot. For tickets and Tantivy
each reader uses its own files. Check each run against the original
counts and ordered hits. For cold runs use private copies from slot
zero and the same page checks as [above](#cold-reads). Set `repeats`
to 1 and pass an empty `queries` array for opening alone or only the
first query for the combined timing. Add `open_ns` to the first
`exact` result’s `first_ns` for each combined sample.

The `audit` object stores the first comparison in `ranked` and the
next two in `replicas`. Run the score check separately from timing.
`queries` in each workload request follows `case_order`. Scores are
little-endian binary64 in fixture ID order, with a binary64 `-1` for
a nonmatch and a little-endian 64-bit count before each query.
