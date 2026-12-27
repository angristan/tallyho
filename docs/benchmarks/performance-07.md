# Tallyho 0.7: opening indexes, filtering and fuzzy search

A fresh reader opened the 100,000-document multi-field index in
**3.57 ms**, down from **11.64 ms**. Its index grew **62.7%**.
The new reader took **11.52 ms** on the old files. Rewriting the
segments made most of the difference. These trials allowed the OS
to cache files. We also [tested with no index pages resident](#when-index-files-leave-the-page-cache).

On a separate two-million-document index, the broad fuzzy prefix took
**2.12 ms** for the top 20 in the static build, down from **4.61 ms**.
That index stayed byte-for-byte identical. The two workloads exercise
different storage layouts.

[Trial data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-07.json) include executable hashes, resource
measurements, queries, totals and ordered results. All inputs were
synthetic. The [earlier comparison with native Tantivy](scale.md) used
different builds and host conditions.

## Opening a multi-field index

The [rectangular workload](../benchmark.md#replay-the-rectangular-workload)
stores a title, body, directory, owner and timestamp for each document.
Every body has a unique ticket term. We committed ten batches of 10,000
rows, then rotated through three reader and writer combinations. The
static musl reader opened each index in 15 fresh processes. The table
gives medians and the full range of `open_index` times. We had read the files to compute index digests
and did not check residency in this first test. The timer excludes process startup.

| Reader on writer | Open, ms | Range, ms | Reader RSS, KiB | Index, bytes |
| --- | ---: | ---: | ---: | ---: |
| 0.6 on 0.6 | 11.64 | 11.48–11.96 | 14,832 | 3,398,871 |
| 0.7 on 0.6 | 11.52 | 11.47–11.82 | 15,140 | 3,398,871 |
| 0.7 on 0.7 | 3.57 | 3.50–3.71 | 11,976 | 5,530,314 |

In 0.6 the reader inflates a gzip directory before searching. A 0.7
writer can put the [directory in mapped bytes](../packed.md#mapped-rectangular-core).
The reader checks the layout and ID boundaries at open. It can compare
ID suffixes in place, retrieve a term through checkpoints every 16 entries
and validate its ordinal against the finite-state transducer. It can
leave most full IDs unassembled. Repetitive directories like this one
give up substantial compression.

The writer still uses gzip for smaller rectangular segments and can
fall back to it when the expanded directory exceeds its budget. Reading
an existing index leaves its layout intact. **Upgrade every reader and
writer before making changes.** A 0.6 reader rejects the new format.
See [compatibility](../compatibility.md) for mixed indexes and client
version requirements.

### Writing

These are medians of three builds per version. Wall time includes
startup, decoding 27,852,940 bytes of input, all commits and shutdown.
The commits column uses the benchmark's internal timer. RSS is the
writer's high-water mark in KiB.

| Writer | Wall, ms | Commits, ms | Peak RSS, KiB |
| --- | ---: | ---: | ---: |
| 0.6 | 565.45 | 414.80 | 22,028 |
| 0.7 | 475.50 | 325.16 | 20,380 |

The [builder](../../tallyho/builder.blood) validates a batch and prepares
the analyzer once. Split writes reuse the document sizes and borrow
slices of the batch. The writer releases posting lists before copying
row metadata. For large segments it [writes the frame in parts](../../tallyho/storage.blood)
and computes its checksum as it goes. These changes apply beyond the
mapped layout. This comparison measures their combined effect.

### Filtering

The table gives warm **microseconds** for 20 hits **with an exact
count**. Each cell is the median of three per-reader medians, with
21 timed calls per reader. Hits sort by decreasing timestamp on a
tie. The independent check computed totals and the 20 expected IDs
from the row numbers. It agreed with every measured page. With and
without a count, IDs and scores agreed in order.

| Query | Matches | 0.6 on 0.6 | 0.7 on 0.6 | 0.7 on 0.7 |
| --- | ---: | ---: | ---: | ---: |
| Most recent | 100,000 | 12.73 | 11.50 | 12.12 |
| `quartztrail` | 10,000 | 776.02 | 558.03 | 529.46 |
| Timestamp ≥ 50,000 | 50,000 | 6,114.90 | 19.37 | 19.38 |
| Tags | 33,333 | — | 235.04 | 237.09 |
| Tags and excluded interval | 26,666 | — | 240.92 | 244.40 |
| Both filters and `quartztrail` | 2,667 | — | 936.79 | 938.62 |

The numeric range improved even on the old index. The engine can bound
the search by [numeric pages](../fast-fields.md) and build eligibility
masks for dense queries. Sparse searches can check individual rows.
The tags request accepts `db` or `api` as a directory substring, vetoes
`test` and excludes owner `b`. The interval excludes timestamps 51,000
through 70,999 inclusive.

The dashes are deliberate. The 0.6 JSON client silently drops
`tag_filters` and treats an excluded numeric range as an inclusion.
Use a [0.7 client](../query.md#global-filters) for these requests,
including on an older index.

## Two million documents

The [ordered workload](../benchmark.md#replay-the-two-million-document-workload)
has one body field and 49,230,888 tokens in 329,540,003 input bytes.
One writer commits 40 batches of 50,000 documents. A fresh reader opens
the 40 segments directly after the writer exits. All 12 builds produced
**245,616,592 bytes** and the same index digest.

Each row summarizes three builds. CPU is user plus system time for
the writer. The range is the fastest and slowest wall time. RSS includes
the pages touched by each process and a floor from the small launcher.

| Source / libc | Write, s | Range, s | CPU, s | Open, ms | Writer RSS, KiB | Reader RSS, KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6 / glibc | 9.69 | 9.65–9.71 | 9.02 | 1.394 | 77,476 | 39,364 |
| 0.7 / glibc | 7.03 | 7.02–7.07 | 6.38 | 1.521 | 76,580 | 39,412 |
| 0.6 / musl | 11.69 | 11.63–11.80 | 11.00 | 1.569 | 62,884 | 36,960 |
| 0.7 / musl | 8.98 | 8.91–9.02 | 8.28 | 1.595 | 58,080 | 37,160 |

Writing took **28% less time with glibc** and **23% less with musl**.
The static writer also used 7.6% less peak memory. Opening this
single-field index took 0.13 ms longer with glibc and 0.03 ms longer
with musl. The gap was under 0.01 ms in a [separate open test](#when-index-files-leave-the-page-cache)
with all pages resident and a shorter request.

### Top 20 without a count

Warm latency in **microseconds**, using Tantivy-compatible norms.
Each cell is the median of three trial medians. Each reader measured
11 calls per query and mode, excluding the first call. For each query
the reader ran exact search first, then `top_k`.

| Query | Matches | 0.6 glibc | 0.7 glibc | 0.6 musl | 0.7 musl |
| --- | ---: | ---: | ---: | ---: | ---: |
| `rare_term` | 20,619 | 171.28 | 165.07 | 183.11 | 173.73 |
| `dense_term` | 1,936,873 | 168.28 | 166.49 | 170.10 | 165.39 |
| `rare_or` | 52,458 | 649.40 | 579.01 | 690.17 | 617.78 |
| `dense_or` | 1,997,010 | 48,570.90 | 41,269.66 | 51,515.20 | 43,841.78 |
| `fuzzy_prefix` | 753,247 | 4,383.17 | 2,121.69 | 4,607.11 | 2,115.16 |
| `phrase` | 181,819 | 7,642.15 | 7,786.00 | 12,384.17 | 12,340.92 |
| `dense_phrase` | 465,160 | 89,071.62 | 89,596.65 | 97,751.96 | 98,377.07 |
| `miss` | 0 | 5.81 | 6.27 | 6.00 | 6.34 |

Both builds cut the dense disjunction by about 15%. Phrase latency
changed little: the glibc `phrase` median rose 1.9%, and `dense_phrase`
took about 0.6% longer in both builds. A miss cost an extra 0.46 µs
with glibc and 0.34 µs with musl. We also sent the miss alone with all
file pages resident and 101 repetitions per mode. The median top-20
time rose from 5.84 to 5.93 µs with glibc and 6.10 to 6.15 µs with musl.

### Broad fuzzy prefix

The `migart` prefix matches 753,247 documents. Here are the medians
in **milliseconds**, with the range of the three top-20 medians.

| Source / libc | With count, ms | Top 20, ms | Top 20 range, ms |
| --- | ---: | ---: | ---: |
| 0.6 / glibc | 4.402 | 4.383 | 4.368–4.401 |
| 0.7 / glibc | 2.086 | 2.122 | 2.082–2.123 |
| 0.6 / musl | 4.632 | 4.607 | 4.597–4.644 |
| 0.7 / musl | 2.128 | 2.115 | 2.066–2.130 |

[0.6](portable.md#two-million-documents) regressed on this query.
The [new decoder](../../tallyho/term_union.blood) marks matching rows
directly in a bitmap when a frame contains 128 single occurrences,
gap widths below eight bits and one-byte positions. It checks the gaps,
padding and positions while decoding. Other frames take the general
path. In this study, top-20 time fell **52% with glibc** and
**54% with musl**.

`th verify` passed on the first index from each build. We used one
visitor built with 0.7 to compare all matching IDs on those four
indexes with membership bitsets generated from the fixture, for all
eight queries. The JSON records the counts in `visited_memberships`.

We checked ranking separately against the 0.6 baseline. Every trial
returned the same ordered IDs and scores in both exact and top-20
searches. Exact totals matched the fixture. `ordered.expected` in
the JSON stores the reference rankings and totals once. The timing
arrays follow `ordered.case_order`.

## Nested search and numeric ties

The next two tables report warm **microseconds** for a single run
per build, with 21 timed calls per case. Treat small differences as
indicative. Each benchmark checks its ranked page against exhaustive
search and `top_k`. Every checked page and total also agreed across
the four builds.

The [nested workload](../../bench/nested.blood) searches 100,000
on-disk documents for 20 hits with a count. It combines boosted exact
matching, fuzzy prefixes, directory substrings and recency. When all
active text leaves select the same posting list, Tallyho can
[scan it once](../nested-execution.md#several-leaves-one-posting-list)
and reuse the score for single occurrences with the same field length.
It still applies each row's own decay, weight and tie-break.

| Query | Matches | 0.6 glibc | 0.7 glibc | 0.6 musl | 0.7 musl |
| --- | ---: | ---: | ---: | ---: | ---: |
| `migration` | 1,743 | 445.66 | 410.89 | 566.13 | 551.37 |
| `absent missing` | 0 | 4.57 | 4.58 | 5.74 | 6.00 |
| `release` | 99,998 | 22,139.55 | 17,456.00 | 25,525.63 | 21,509.55 |
| `releas` | 99,998 | 16,550.84 | 12,879.00 | 19,159.15 | 15,896.03 |
| `src` | 100,000 | 11,632.06 | 9,076.21 | 12,172.44 | 9,885.91 |
| `app` | 99,421 | 12,461.54 | 9,822.93 | 12,860.92 | 11,237.78 |
| `migration release` | 100,000 | 22,175.05 | 17,235.59 | 25,755.18 | 20,670.92 |
| `migrat releas` | 1,168 | 8,841.99 | 7,219.88 | 11,082.49 | 9,456.30 |

The [recent workload](../../bench/recent.blood) keeps 100,000 documents
in memory and returns 50 hits with a count. Values increase, appear
in a permuted order or tie across the entire index. The exact tag filter
keeps three quarters of the rows. For a constant page tied at the
cutoff, the collector can compare literal IDs before copying a candidate.

| Values | Matches | 0.6 glibc | 0.7 glibc | 0.6 musl | 0.7 musl |
| --- | ---: | ---: | ---: | ---: | ---: |
| Stamp | 100,000 | 21.22 | 18.29 | 21.88 | 17.43 |
| Stamp + filter | 75,000 | 197.16 | 192.75 | 208.57 | 202.02 |
| Spread | 100,000 | 788.42 | 524.66 | 793.00 | 529.67 |
| Spread + filter | 75,000 | 789.21 | 583.78 | 796.96 | 590.46 |
| Tied | 100,000 | 1,147.85 | 550.66 | 1,142.93 | 530.36 |
| Tied + filter | 75,000 | 1,142.46 | 659.19 | 1,117.41 | 575.25 |

All six recent pages ran faster in both builds. For the static
executable the largest absolute improvement came on tied values
without a filter, from 1.14 to 0.53 ms. The nested `release` search
fell from 25.53 to 21.51 ms. The two-word miss took 0.26 µs longer.

## When index files leave the page cache

A new process can still read files from memory. We repeated the open
test with **all** and **none** of the index's file pages resident in
Linux's page cache. The mapped layout reduced median open time in both
conditions on the 100k multi-field index. On the 2M single-field index
the versions took similar times on the same files.

| Index and build | All pages resident | No pages resident |
| --- | ---: | ---: |
| 100k musl, 0.6 on 0.6 | 11.68 | 17.41 |
| 100k musl, 0.7 on 0.6 | 11.60 | 17.23 |
| 100k musl, 0.7 on 0.7 | 3.72 | 10.40 |
| 2M 0.6 glibc | 1.52 | 191.64 |
| 2M 0.6 musl | 1.67 | 192.87 |
| 2M 0.7 glibc | 1.53 | 190.54 |
| 2M 0.7 musl | 1.67 | 192.26 |

These are median `open_index` times in **milliseconds**. We rotated the
build order and alternated which condition ran first. Each 100k row
covers 15 launches per condition with the static build and the empty
request. The 2M rows cover 20 per condition with a single miss query.
The query ran after the open timer stopped. Every 2M cold launch
recorded 80 major page faults, compared with zero when warm.

We used private Btrfs copies, verified against the index digests.
Before a cold launch, we synced each file and requested eviction with
`POSIX_FADV_DONTNEED`. For a warm launch we read any file with missing
pages. We checked residency with `mincore` immediately before launch.
This leaves the machine's other files alone. Executable pages, filesystem
metadata and device caches could stay warm. See `page_cache` in the
[trial data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-07.json).

## Retrieval checks

We replayed the [passage fixtures](../passage-benchmark.md) with
lexical search and native latent semantic analysis (LSA). The two
fixtures, each in short and extended form, gave eight paired runs.
We compared each method's full output after removing timing fields.
Across 400 whole-conversation and 400 grouped query results, the
rankings, scores and citations matched 0.6. Each side returned 1,982
hits. The grouped results contained 1,967 second matches.

`passage_replay` records the method digests, counts and index sizes.
These checks cover compatibility on synthetic examples. See the
[judged passage study](passages.md) for relevance measurements with
pretrained encoders.

## Build targets

Sizes of the stripped `th` executable alone, in bytes:

| Linux target | `3`, bytes | `s`, bytes | `z`, bytes |
| --- | ---: | ---: | ---: |
| x86-64 | 5,483,472 | 4,573,520 | 3,628,304 |
| ARM64 | 4,514,464 | — | — |

We ran the x86-64 Linux builds natively and checked generic CPU support
with QEMU `qemu64`. The ARM64 build ran under QEMU `cortex-a53`.
Each copied binary ran without adjacent files or programs on `PATH`.
ELF inspection found no interpreter, shared libraries or runtime search
paths. The application outputs had no Nix store references.

The [interchange checks](../../tests/cross_platform.py) exchanged
indexes in both directions, including old and new segments, filtered
pages and updates. We also checked migration from earlier formats and
downgrade refusal. These checks cover Linux on two little-endian
architectures. We have no native ARM64 timing or macOS execution
results. See [build targets](../compatibility.md#build-targets) for
the experimental Mac targets.

## Reproduce

| Local source | Revision |
| --- | --- |
| 0.6 | `0f44d2b7593b8f8a1d2fad0971b152c18ed5be8a` |
| 0.7 | `e232a465483c3c8a3bec6da52609db4316158d89` |

We used an Intel Core Ultra 7 356H, logical CPU 5, Linux x86-64,
Btrfs, Python 3.14.10 and the same [Nix recipe](../../bench.nix)
for both versions. Blood 0.0.23 came from [blood-nix 0.4.1](../../nix/blood.nix).
Both benchmarks used release optimization `3`, a generic CPU target
and LTO off. The static build also changes compiler and linker settings.
Compare versions within a build. We used a shared host and left the
system-wide file cache intact. Only the separate page cache tests
requested eviction, and only for their private index files.

From the 0.7 repository root with a local 0.6 revision available,
use the same logical CPU for both versions. Replace `5` if needed:

```sh
(
set -eu
umask 077
old=$(mktemp -d)
trap 'rm -rf -- "$old"' EXIT
git archive 0f44d2b7593b8f8a1d2fad0971b152c18ed5be8a | tar -xf - -C "$old"
before=$(nix-build --no-out-link bench.nix --arg src "$old")
after=$(nix-build --no-out-link bench.nix)
for bin in bench-th bench-static; do
  versions="07 06"
  if [ "$bin" = bench-static ]; then versions="06 07"; fi
  for version in $versions; do
    out=$before
    if [ "$version" = 07 ]; then out=$after; fi
    for mode in nested recent; do
      taskset -c 5 "$out/bin/$bin" "--$mode" 100000 21 > "$version-$bin-$mode.json"
    done
  done
done
)
```

For the disk trials, generate the [rectangular](../benchmark.md#replay-the-rectangular-workload)
and [ordered](../benchmark.md#replay-the-two-million-document-workload)
streams once. Use the same input for each build, a fresh directory
for each writer and the [driver's `child` function](../../tests/tantivy.py)
for process time and peak RSS. The ordered trials rotate the four
builds; `ordered.trials[].order` gives the sequence. Run one process
at a time. `earlier_development_run` keeps a separate, noisier set of
measurements from earlier binaries. It shares the input and expected
rankings with `ordered` and is excluded from all tables above.
