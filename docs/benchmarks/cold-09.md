# Cold reads in Tallyho 0.9

Opening an index of two million documents and running a counted top-20 search for
`quasar` took **28.225 ms on musl and 28.081 ms on glibc** with
`3a56897`. The 0.8 index held 20,619 matches in 40 segments. Across
four measured 0.9 revisions, **79 of 79** trials in the rotated
comparisons finished below 50 ms. The slowest took 41.275 ms.
One separate [shell run](#checking-the-shell-example) took
83.254 ms.

The largest change was the amount of data read. For this query the
median process input fell from 120,392 to 7,908 KiB on static musl.
The goal applies to this query and corpus. Broader queries, and even
some sparse terms in different dictionary pages, took longer.

## Paired cold trials

Arrows compare **0.8 → 0.9** (`f6f1b88` → `26232d7`). Each trial uses
a fresh process with all index file pages absent from the Linux page
cache. Times are medians of opening plus the first counted search.
The `get` rows include reading `d00000000` from the same reader
before the search. Trials are per build. Major page faults and
filesystem input are whole-process medians for musl. A single
value means the two medians agree.

| Query | Matches | Trials | musl, ms | glibc, ms | Faults | Input, KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `quasar` | 20,619 | 8 | 123.464 → 28.466 | 120.762 → 27.751 | 40 | 120,392 → 7,908 |
| `get`, then `quasar` | 20,619 | 8 | 111.667 → 32.067 | 109.782 → 31.821 | 41 | 122,244 → 12,572 |
| Rare OR | 52,458 | 6 | 107.135 → 43.364 | 105.191 → 43.177 | 40 → 74 | 120,392 → 9,952 |
| `w8315` | 308 | 6 | 201.142 → 61.947 | 199.934 → 62.964 | 80 → 81 | 165,676 → 11,920 |
| `w155` | 26,503 | 6 | 122.381 → 33.936 | 120.745 → 35.042 | 40 | 120,392 → 9,184 |
| Range `w8315`–`w8315` | 308 | 8 | 208.530 → 105.546 | 207.705 → 105.884 | 80 → 161 | 165,676 → 17,848 |
| `"database migration"` | 181,819 | 6 | 115.380 → 35.877 | 112.290 → 35.486 | 40 | 120,392 → 7,908 |
| Common OR | 1,997,010 | 6 | 123.403 → 124.436 | 118.741 → 122.567 | 40 | 120,392 |
| `"w0 w1"` | 465,160 | 6 | 140.125 → 140.423 | 134.951 → 137.304 | 40 | 120,392 |
| Range `w2`–`w9` | 1,999,984 | 6 | 465.217 → 471.927 | 458.212 → 453.172 | 80 | 191,120 |
| Range `w2z`–`w9z` | 1,999,684 | 6 | 425.626 → 433.612 | 419.264 → 414.802 | 80 | 191,120 |

The rare OR combines `quasar`, `nebula` and `pulsar`; the common OR
uses `w0` through `w3`. Ranges are inclusive. Both endpoints in
`w2z`–`w9z` fall between dictionary entries. A term search for `w8315` and
a one-word range match the same 308 documents. The range has
to locate both boundaries.

The first 50,000 documents fit in one segment:

| Query | Matches | Trials | musl, ms | glibc, ms | Faults | Input, KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `quasar` | 516 | 8 | 4.228 → 1.827 | 3.953 → 1.745 | 1 | 3,008 → 196 |
| `get`, then `quasar` | 516 | 8 | 6.925 → 6.828 | 6.730 → 6.661 | 2 | 4,860 |
| Range `w2`–`w9` | 49,999 | 10 | 12.070 → 12.020 | 11.591 → 11.706 | 2 | 4,772 |
| Range OR `quasar` | 49,999 | 8 | 25.919 → 25.199 | 23.367 → 23.423 | 2 | 4,772 |
| Range `w2z`–`w9z` | 49,993 | 6 | 11.619 → 11.627 | 11.073 → 11.382 | 2 | 4,772 |

On that segment, reading the first document restores normal read-ahead
for the whole index. On 2M, the other 39 mappings retain the sparse
hint. Across all four builds, 52 of 52 rotated 0.9 trials with `get`
at 2M finished below 50 ms. The slowest took 38.561 ms. The 50 ms
target covers the search without `get`.

### Checking the shell example

The [shell example](#run-one-cold-trial) makes a fresh private copy
on every run. On `3a56897` the first check took
**83.254 ms**: 42.464 ms to open and 40.789 ms to search.
The first check with `get` took 31.409 ms. We then ran 20 more
of each, alternating which ran first. All 20 direct searches finished
below 50 ms. Across all 21 checks per case, including the first:

| Case | Median, ms | Slowest, ms | Under 50 ms |
| --- | ---: | ---: | ---: |
| `quasar` | 35.391 | 83.254 | 20 / 21 |
| `get`, then `quasar` | 38.627 | 59.924 | 17 / 21 |

The 40 follow-ups had no shared swap activity and 95 µs of full
memory stalls across the batch. We have no such counters for the
first two checks and cannot attribute the slow first open. Earlier
checks on `380add5` took 30.122 ms and 54.680 ms respectively.
All these checks are separate from the rotated comparisons.

## What changed

On this Btrfs filesystem, read-ahead is 4,096 KiB. A short posting list
can bring in much more than the query needs, once per segment. On Linux,
[the reader](../../tallyho/cold.blood) asks for `MADV_RANDOM` after
checking the header and FST of a paged mapping of at least 1 MiB.
Reading a record, verifying the segment or reading a list of at least
64 KiB requests `MADV_NORMAL` once for that mapping. Expansions do the
same at 256 terms covering at least a quarter of the dictionary. Explicit
`term_set` lookups consider each term separately.

For a broad text range, waiting until after binary search to switch
hints can already cost extra reads. While random advice is active on
the matching field and the dictionary has at least 256 terms, the reader
estimates the insertion rank of each supplied bound from the FST, even
if the word is absent. Each probe examines at most 1,024 arcs. Ordinary
dictionary lookup always determines the range. Both hints are best
effort. The [regression tests](../../tallyho/cold_tests.blood) also check postings
and corruption handling before and after a stored-document read.

## Native comparison

Nine trials per row and workload, rotating static Tallyho 0.8, static
0.9 (`3a56897`) and native Tantivy 0.26.2. **Open only** uses a separate request
with no query. The next three times are medians in ms for the `quasar`
request. Combined uses the sum in each trial, so it can differ from
the sum of the two medians. Faults and input cover the query process.

| Corpus | Engine | Segments | Open only | Open | First | Combined | Faults | Input, KiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2M | 0.8 | 40 | 6.864 | 6.303 | 107.588 | 113.508 | 40 | 120,392 |
| 2M | 0.9 | 40 | 6.824 | 6.263 | 20.956 | 27.152 | 40 | 7,908 |
| 2M | Tantivy | 5 | 45.038 | 40.361 | 11.146 | 50.954 | 38 | 58,112 |
| 10M | 0.8 | 200 | 663.329 | 672.238 | 151.679 | 824.349 | 336 | 841,796 |
| 10M | 0.9 | 200 | 31.250 | 33.462 | 107.307 | 139.134 | 200 | 37,060 |
| 10M | Tantivy | 4 | 38.054 | 36.301 | 28.622 | 65.514 | 35 | 57,428 |

Both engines counted 20,619 matches at 2M and 103,093 at 10M. The
[Tantivy timer](../../tests/native-tantivy/src/main.rs) starts after
query and collector construction and stops before retrieving stored
IDs. The [Tallyho timer](../../bench/main.blood) includes query
planning and returning IDs. Their segment counts and layouts differ.

### Opening 200 segments

Before the [prefetch change](../../tallyho/storage.blood), the reader
requested the start and end of only the newest 64 segments. On this
200-segment corpus, opening caused 272 major faults in each trial,
consistent with two per remaining segment. With `26232d7`, opening
alone took **778.736 ms** and read
**655,800 KiB**. Random advice for sparse lookups takes effect only after
the reader checks those headers and the FST.

With `3a56897`, a paged manifest gets up to 512 requests totaling
at most 25 MiB. On this index the first 96 KiB covers even the largest
header (96,120 bytes). The last 4 KiB covers the FST (at most
2,215 bytes) and checksum. Actual reads depend on file sizes and
the filesystem. The [full sample set](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/cold-09.json) includes the
intermediate revision `380add5`, which budgeted two requests per
file for the newest 256 segments.

Opening alone fell to **31.250 ms** and **25,292 KiB**. The first
query took longer, from 36.786 to 107.307 ms: the reader now
faults in posting data that earlier reads could bring in incidentally.
Opening plus search fell from 813.696 to 139.134 ms. Tantivy, with
4 segments, still had the faster combined time at 10M.
Tallyho was faster on the 2M comparison.

### After 100 commits

Each [commit](performance-09.md#search-after-each-commit) replaced
eight rows and deleted two. We measured the same counted query on
the resulting index and on a compacted copy. Each cell shows a median
over six fresh processes per build, rotating the order. Times in ms
include opening and the first search. The final two columns show
whole-process input on static musl.

| Index | Segments | Matches | 0.8 | Fixed | By size | Fixed KiB | By size KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2M, edited | 140 | 20,807 | 298.716 | 43.995 | 43.189 | 7,908 | 7,908 |
| 2M, compacted | 23 | 20,807 | 74.379 | 75.853 | 78.086 | 52,048 | 52,048 |
| 10M, edited | 300 | 103,282 | 948.407 | 362.596 | 167.245 | 237,340 | 37,060 |
| 10M, compacted | 115 | 103,282 | 470.610 | 373.745 | 360.786 | 262,776 | 262,776 |

**Fixed** (`380add5`) prefetches the newest 256 segments in manifest
order. With 200 original segments plus 100 small updates, it leaves
44 original segments uncovered. **By size** (`3a56897`) starts with
the newest file on long lists and reserves one unit per file up
to 50 KiB and two above it. Files up to 100 KiB need only one call.
All 300 segments fit: 500 units, 500 calls and 20,715,100 bytes.
Opening fell from 275.247 to 53.695 ms.

Separate open-only probes checked file residency with `mincore`
after the process exited. Under the fixed limit the first 44 segments
each had at least 1 MiB resident. With the size budget none did.
Major faults fell from 88 to 0 and input fell from 228,216 to
25,292 KiB in those two probes.

Compaction changes the layout. All 115 headers on the compacted 10M
index exceed 96 KiB. The largest is 920,989 bytes. Both prefetch
policies can reach every file, but neither covers a complete header.
This query took longer after compaction on both 0.9 builds.

We repeated both 2M batches after the shared cgroup recorded memory
stalls. The replacement compacted run had none. For the edited index
we repeated the batch a second time with counters around each process.
All 18 timed processes had zero swap activity and zero full memory
stalls. The cgroup recorded some activity between them. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/cold-09.json)
include the medians of the three excluded batches under `excluded_trials`.

## Warm files

With the files fully resident, the timed path still opens a fresh
reader. All retained warm runs had zero major faults and zero filesystem
input. We excluded two complete 28-process sequential retrieval
batches. One glibc process in the first batch and two in the second
each recorded a major fault and 12 KiB of input. For the replacement
batch we ran each executable once before timing and read all four
binaries through before preparing the index for each trial.

| Query | Trials | musl, ms | glibc, ms |
| --- | ---: | ---: | ---: |
| `quasar` | 8 | 1.596 → 1.658 | 1.493 → 1.536 |
| `get`, then `quasar` | 8 | 2.026 → 2.129 | 1.954 → 1.988 |
| Same, first 50K | 6 | 0.304 → 0.331 | 0.267 → 0.297 |
| Range `w2`–`w9` | 4 | 227.781 → 227.432 | 212.190 → 211.606 |

For a retained reader, [stored-document retrieval](../../bench/store.blood)
uses an untimed pass over the same IDs and includes checksum work.
Across seven trials per build, sequential retrieval took
**2,505 → 2,508 ns/get** on musl and **2,088 → 2,092** on glibc.
At random it took **2,896 → 2,899** and **2,440 → 2,438 ns/get**,
respectively. All retrieval digests matched.

## Final build confirmation

The paired cold and warm tables use `26232d7`. Revision `4e8f032` restores
normal read-ahead for broad phrase prefixes, regex phrase slots,
exact and fuzzy suggestions, and spelling candidates. We repeated
a 112-process check at `4e8f032`, `380add5` and `3a56897`. Here is
the final comparison with 0.8:

| Query | Matches | Trials | musl, ms | glibc, ms | Faults | Input, KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `quasar` | 20,619 | 6 | 107.257 → 28.225 | 105.490 → 28.081 | 40 | 120,392 → 7,908 |
| `get`, then `quasar` | 20,619 | 6 | 110.708 → 32.816 | 109.995 → 33.113 | 41 | 122,244 → 12,572 |
| Range `w2`–`w9` | 1,999,984 | 4 | 457.222 → 463.884 | 443.142 → 436.942 | 80 | 191,120 |
| Phrase prefix | 8,192 | 6 | 2.868 → 2.512 | 2.648 → 2.214 | 1 | 112 → 20 |
| Regex phrase | 8,192 | 6 | 3.387 → 2.996 | 2.973 → 2.515 | 1 | 112 → 20 |

The first three rows use the same 2M index. The last two use a single
1,233,759-byte segment with 8,192 records. Each body contains
`once` followed by one of 256 words of the form `abcdXYxy`, where
X and Y independently range from a through p. Number rows from 0,
use X for the low four bits and Y for the next four, set the ID to
`id` followed by 10,000 plus the row number, and store 128 copies
of `x` in `stored`. The phrase prefix is
`once abcd`; the regex slots are `once` and `abcd.*`. See the
[fixture](../../tallyho/cold_tests.blood) for the corresponding
suggestion and spelling checks.

## Reproduce

1. Build [bench.nix](../../bench.nix) at `f6f1b88` (unchanged 0.8
   engine with the same `get_id` timer), `26232d7`, `4e8f032`,
   `380add5` and `3a56897`. Run `nix-build bench.nix --no-out-link`
   at each revision. Use `bin/bench-static` for musl and `bin/bench-th`
   for glibc. All use Blood 0.0.23,
   `--release --opt 3`, generic CPU and LTO off. Build the [native
   comparator](../../tests/native-tantivy/README.md) with Rust 1.97.1
   in release mode.
2. Use [the ordered corpus](../../tests/tantivy.py) with
   `corpus(Path("stream"), 2000000, 24, 50000)` or 10000000 rows.
   Feed the stream to the 0.8 static binary with `--stream INDEX` and
   to `native-tantivy stream NATIVE`. For the 50K index, ingest only
   the first line. To make the edited and compacted copies, replay
   [the update schedule](../../tests/native-tantivy/README.md#check-every-matching-score)
   and copy the Tallyho index at the end of each phase, before the
   example removes its scratch directory. Use private copies of the files.
3. Before each trial, `fsync` each index file. For a cold trial use
   `POSIX_FADV_DONTNEED` on those files only. For a warm trial read
   each file through. Require two `mincore` passes showing every page
   absent or every page resident, respectively. Leave the system cache
   alone. Pin to CPU 6. The [1,340 samples](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/cold-09.json) include the
   trial order, raw rows, requests, executable hashes and page digests.
   This count excludes six residency probes, the 44 shell checks above
   and 110 runs from the five excluded batches.
4. Send the recorded JSON to `--json INDEX` or `native-tantivy read NATIVE`.
   Each request uses one repeat. Add `open_ns`, any `get_ns` and
   `exact[0].first_ns` before taking the median. Compare counts and
   ordered hits and scores across Tallyho builds for both collectors.
   For retrieval use `--store sequential INDEX 50000 2` and
   `--store random INDEX 1000 25 173`.
5. Linux child `rusage` counters cover the whole process including
   repeats, the top-only calls and output. Input is `ru_inblock / 2`
   KiB. The search timers exclude process startup and JSON output.

For the 1,340 trials, the shared cgroup recorded 28 pages swapped in
and none swapped out. Full memory stalls totaled 223.63 ms.
These counters include other jobs. Metadata, executables and device
caches can stay warm. Short series on this shared Intel Core Ultra 7
356H running Linux 7.3.8 give no guarantee of tail latency or performance
on another storage stack.

### Run one cold trial

For a single Tallyho run, set `index` to the 2M directory from step 2
and `bench_bin` to the absolute path of the executable. Run from the
repository root with GNU coreutils, util-linux and `jq`. This example
uses `dd` to request eviction of each private file and `fincore` to
check residency twice. Set `case_name=index-post-cold` to include `get`.

```bash
(
set -eu -o pipefail
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp -a --reflink=auto "$index" "$work/index"
git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/cold-09.json |
  jq -ce --arg k "${case_name:-index-rare_term-cold}" '.samples[$k].request' > "$work/query"
for f in "$work/index"/*; do
  sync "$f"
  dd if="$f" of=/dev/null iflag=nocache count=0 status=none
done
for pass in 1 2; do
  fincore -nro PAGES -- "$work/index"/* | awk '$1 != 0 {exit 1} END {if (!NR) exit 1}'
done
taskset -c "${cpu:-6}" "$bench_bin" --json "$work/index" < "$work/query" |
  jq -e 'select(.documents == 2000000 and .exact[0].total == 20619 and
                .exact[0].hits == .top_k[0].hits) |
         {open_ns, get_ns, first_ns: .exact[0].first_ns,
          combined_ms: ((.open_ns + (.get_ns // 0) + .exact[0].first_ns) / 1e6)}'
)
```
