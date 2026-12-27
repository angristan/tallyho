# Compaction, durable writes and ranking in Tallyho 0.11

On ten million documents, compaction took **36.0 seconds**, down from
**70.2 seconds** in 0.10. A repeat on the same legacy input took
**33.4 versus 67.3 seconds**. Both versions wrote identical files.
Native Tantivy 0.26.2 took 32.1 and 32.2 seconds respectively.

The median small commit improved in both run orders on all three
corpora. The 10M replay as a whole was 5.3% slower in one order and
1.0% faster in the other. The writer made 208 sync calls instead of 400
over 100 commits, but wrote 9.5 times as many bytes at 10M. A single
`fsync` still took **2.38 seconds** in one trace.

All 293,345,947 matching ID and score pairs reproduced the [0.10
results](performance-010.md). The [ranking checks](#ranking-and-score-checks)
distinguish canonical top-20 agreement from differences in ordinary
collector output and deeper rankings. See the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-011.json)
for both run orders, per-commit times, checksums and limits, and the
[vector study](ann-011.md) for graph updates and memory.

## Compaction

The ordered corpora have one text field and fixed-width IDs. Each row
has 12–36 random tokens (24 on average), plus special terms. The 100K
tickets have multiple text fields, tags and a timestamp. Each corpus
received 100 commits before compaction. Each commit replaced eight IDs
and deleted two. The 1,000 affected IDs were distinct.

We timed the compaction call separately from the reader reload. Peak
resident memory covers the whole process. Each cell with two results
gives **first run / reverse order**. The first run compacted a copy of
each engine's own updated index. In the repeat, both Tallyho versions
started from separate copies of the same 0.10 updated index. Tantivy
used a copy of its own updated index in both runs.

| Corpus | Engine | Logical segments: clean → updated → compacted | Compact, s | Reload, ms | Peak RSS, MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K tickets | 0.10 | 10 → 110 → 4 | 1.420 / 1.599 | 7.4 / 11.4 | 78 / 79 |
| 100K tickets | 0.11 | 10 → 110 → 4 | 1.395 / 1.555 | 6.6 / 9.6 | 79 / 79 |
| 100K tickets | Tantivy | 3 → 103 → 1 | 0.450 / 0.533 | 10.4 / 10.7 | 44 / 44 |
| 2M | 0.10 | 40 → 140 → 23 | 12.957 / 15.253 | 36.1 / 45.4 | 216 / 216 |
| 2M | 0.11 | 40 → 140 → 23 | 5.949 / 9.241 | 37.9 / 35.2 | 225 / 225 |
| 2M | Tantivy | 5 → 105 → 1 | 5.933 / 6.652 | 29.5 / 23.9 | 284 / 284 |
| 10M | 0.10 | 200 → 300 → 115 | 70.229 / 67.311 | 164.8 / 287.0 | 743 / 735 |
| 10M | 0.11 | 200 → 300 → 115 | 35.974 / 33.359 | 328.8 / 532.5 | 733 / 663 |
| 10M | Tantivy | 4 → 104 → 1 | 32.083 / 32.164 | 91.0 / 147.9 | 1,194 / 1,387 |

The [ordered compactor](../../tallyho/compaction.blood) validates
stored word codes and reuses them when the source spelling is already
a normalized token. It rebuilds positions and postings from the stored
record, translating ordinals to the output dictionary. Other rows use
the ordinary decoder. A chunk that no longer qualifies for the
[ordered format](../flat.md) goes through the general builder. There
was little change on tickets. The 10M compaction process used
29.6 / 30.2 CPU seconds in 0.11 versus 62.2 / 64.9 in 0.10. Reload
after compaction took longer in both trials.

The compacted Tallyho results matched byte for byte, including `CURRENT`
and all 142 output segment files across the three corpora. `th verify`
also passed on all six updated and compacted 0.11 snapshots.
Compaction increased the 10M file total from 1,228,494,094 to
1,264,934,308 bytes. Fewer segments need not mean a smaller index.

## Small durable commits

Each process opened its own pre-read copy, ran the initial queries,
then committed, reloaded and queried 100 times. Each query ran once
with a count and once without. The table excludes initial opens from
percentiles and includes them in process time. The first run used
0.10, 0.11, Tantivy. The second reversed that order. Times in each
cell give **first / reverse**. The timers cover Tallyho's
[`commit(root, batch)`](../../tests/updates.blood) or Tantivy's
[deletes, inserts and commit](../../tests/native-tantivy/src/updates.rs).
Tantivy reused one single-threaded writer with automatic merges disabled.
Writer creation was outside the commit timer. Both engines used durable
commits.

| Corpus | Engine | Commit p50, ms | Commit p95, ms | Commit p99, ms | Reload p50, ms | Whole process, s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 100K | 0.10 | 5.45 / 5.30 | 6.22 / 5.61 | 7.63 / 5.69 | 0.24 / 0.26 | 1.229 / 1.143 |
| 100K | 0.11 | 3.23 / 3.30 | 3.80 / 3.58 | 5.90 / 6.21 | 0.41 / 0.40 | 0.953 / 0.978 |
| 100K | Tantivy | 39.05 / 38.72 | 44.88 / 45.47 | 52.88 / 67.33 | 0.90 / 0.96 | 5.015 / 5.037 |
| 2M | 0.10 | 5.78 / 5.54 | 7.77 / 8.76 | 8.25 / 20.44 | 0.50 / 0.49 | 4.544 / 4.541 |
| 2M | 0.11 | 5.09 / 3.75 | 9.07 / 5.19 | 11.07 / 6.79 | 0.51 / 0.63 | 4.296 / 4.482 |
| 2M | Tantivy | 43.22 / 48.62 | 56.10 / 57.72 | 105.05 / 60.41 | 1.04 / 1.19 | 13.884 / 14.265 |
| 10M | 0.10 | 8.33 / 8.34 | 47.64 / 54.07 | 163.10 / 314.39 | 0.98 / 1.06 | 20.963 / 22.340 |
| 10M | 0.11 | 6.31 / 5.82 | 11.05 / 20.51 | 19.67 / 38.85 | 1.15 / 1.17 | 22.082 / 22.121 |
| 10M | Tantivy | 46.94 / 41.86 | 164.79 / 66.41 | 234.54 / 148.07 | 1.15 / 1.20 | 50.138 / 48.795 |

At 10M, p99 fell in both trials, but a p99 over 100 commits leaves out
the slowest commit. The first 0.11 run spent 2.139 seconds writing,
including a 1.491-second commit at step 96. The 0.10 run spent 1.938
seconds. In reverse order those totals were 1.081 and 3.009 seconds. The
search timers account for most of the process: 19.80 / 20.88 seconds
in 0.11 versus 18.90 / 19.20 in 0.10. The data include every commit
and reload.

### Ten pairs with a cheap query

We replayed the same 10M batches on fresh copies ten more times per
version. To reduce the time between commits, each reload was followed
by a single term query with no matches, again with and without a count.
The versions alternated going first. Each row pools 1,000 commits
or reloads. Times are milliseconds.

| Version | Commit p50 | p95 | p99 | Maximum | Commits ≥10 ms | Reload p50 | Reload p99 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.10 | 5.707 | 8.890 | 12.622 | 56.023 | 34 | 0.924 | 7.946 |
| 0.11 | 3.272 | 5.899 | 6.820 | 9.514 | 0 | 0.902 | 1.727 |

The 0.11 median commit was lower in all ten pairs. In 0.11 the 960
ordinary commits had a median of 3.265 ms. The 40 that also wrote a
pack took 6.144 ms at the median. This faster replay did not reproduce
the long stalls in the mixed workload. Both the query load and the
interval between commits changed.

### Syncs and bytes written

An eligible [small append](../transactions.md#small-commits) adds a
complete frame to `CURRENT`. The writer syncs the temporary file,
renames it and syncs the directory. When the run fills, it first
publishes an immutable [pack](../format-v3.md#inline-frames-and-packs)
using the same two barriers. Each logical segment keeps its own
scoring statistics. The reader can reuse the previous snapshot, but
it must check the pack contents again. This adds work on reload.

In two separately traced runs per version and corpus, 96 of the
100 new commits needed two syncs; steps 25, 49, 73 and 97 needed
four. Every 0.10 commit needed four. The byte counts below sum successful
file writes, excluding stdout. They measure application writes. Device
traffic and filesystem compression can differ.

| Corpus | 0.10 bytes written | 0.11 bytes written | Largest 0.11 commit, bytes | External segment files, 0.10 → 0.11 | Final `CURRENT`, bytes, 0.10 → 0.11 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K | 347,597 | 4,237,649 | 81,057 | 110 → 14 | 422 → 13,488 |
| 2M | 271,211 | 3,122,333 | 59,653 | 140 → 44 | 542 → 10,162 |
| 10M | 333,500 | 3,184,622 | 60,293 | 300 → 204 | 1,182 → 10,802 |

All three final snapshots grew by just 792 bytes versus 0.10. The extra
traffic comes mainly from rewriting the unsealed run on each commit.
A full 24-frame run writes each frame to `CURRENT` 12.5 times on
average. The byte limit can seal a run earlier.

On the 2M stream we also varied the frame limit. The pilots used early
builds, with separate integrity and reader changes in the 24-frame
build. The counts were repeatable in both trials; timings varied.

| Frame limit | Packs installed | Syncs | Bytes written |
| ---: | ---: | ---: | ---: |
| 8 | 12 | 224 | 1,330,717 |
| 16 | 6 | 212 | 2,222,269 |
| 24 | 4 | 208 | 3,122,333 |
| 32 | 3 | 206 | 4,024,525 |

We chose 24 to keep the extra publication below one commit in twenty
on this workload. Going to 32 saved two more syncs at the cost of
another 902,192 bytes. Eight or sixteen reduced bytes at the cost of
more rollovers. The 24-frame limit does not guarantee a latency target.
The 192 KiB cap and gaps between frame IDs can trigger more frequent
rollovers, and a large application checkpoint adds to every rewrite.

### A slow sync can dominate a run

On 10M, syncs accounted for 93.2% and 98.0% of the total traced 0.11
commit time. Median time outside those calls was 0.757 and 0.688 ms.
In the second trace, step 78 took **2,385.703 ms**. Its two `fsync`
calls took 2,383.139 and 1.802 ms. The second-slowest commit took
637.800 ms. An earlier 32-frame pilot also had a 3,469.473 ms commit,
including one 3,462.370 ms `fsync`. Neither extreme occurred during a
rollover. The traces establish where these calls blocked. They do
not establish which device or kernel activity caused the delay, or
explain the separate untraced stalls.

## Search on a fixed snapshot

The [ticket query](../../tests/multifield.py) combines `title:deploy OR
body:timeout` with `repo=db`, `owner=a` and a timestamp range. It still
matches 2,620 of the original 100,000 rows after a single change to
`d00050001`. We tested 0.11 on both its own layout and the 0.10 layout
to distinguish the cost of an inline frame from other changes.

These are counted medians of process medians, in microseconds on
tickets and milliseconds on the ordered four-term OR. Changed
snapshots used all six orders of the three configurations. On clean
tickets both versions read the same files in ten alternating pairs.
The two series used the initial benchmark and the final one after the
[vector filter change](ann-011.md#search-after-large-deletions).
Each includes a fresh 0.10 control.

| Snapshot | Initial: 0.10 / 0.11 / 0.11 reading 0.10 | Final: 0.10 / 0.11 / 0.11 reading 0.10 |
| --- | ---: | ---: |
| Clean tickets, µs | 186.7 / 188.8 / — | 200.2 / 203.7 / — |
| One replacement, µs | 189.0 / 199.6 / 200.6 | 201.9 / 213.0 / 209.3 |
| One deletion, µs | 192.7 / 201.3 / 200.9 | 203.3 / 213.4 / 208.5 |
| Tickets after 100 commits, µs | 545.4 / 556.4 / 551.6 | 626.3 / 653.9 / 690.8 |
| 2M after 100 commits, ms | 16.03 / 17.00 / 17.53 | 18.43 / 18.02 / 18.56 |
| 10M after 100 commits, ms | 72.62 / 79.00 / 79.55 | 96.21 / 90.59 / 98.08 |

The single-replacement ticket query was about 5.5% slower in both
series. Most of the difference persisted on the 0.10 layout. On the
10M OR the direction changed. In the second series the six 0.11 process
medians ranged from 80 to 190 ms. Other jobs were running. These data
cannot isolate a cause for the search differences.

The initial benchmark also ran against Tantivy in forward and reverse
order. After the same ticket replacement, the counted medians were
198.0 µs (0.10), 213.6 µs (0.11) and 497.2 µs (Tantivy). On 10M, the
rare OR took 3.55, 3.65 and 2.65 ms respectively. The dense OR took
67.31, 65.81 and 111.17 ms. These are only two processes per cell.
The [native comparator](../../tests/native-tantivy/README.md) prepares
queries and resolves stored IDs outside the search timer. Tallyho
includes query planning and returning IDs.

## Ranking and score checks

Across the initial opens, mixed commits and compaction probes, all
**1,545 totals per engine** matched the expected membership masks in
each direction. Both Tallyho versions agreed on every ordered hit and
score with and without a count. In the first direction, Tantivy's
ordinary counted collector chose the same set as Tallyho on 420 pages
and the same order on 108. In the reverse run those numbers were 448
and 111. Segment layout and tied cutoffs influence these comparisons.

Tantivy's own counted and top-only collectors differed in membership
11 times in each direction, all on the 10M four-term OR. In the first
run, six cutoffs were equal and five differed by one binary32 step.
The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-011.json) give both cutoffs, differing hits and
commit numbers.

The separate [score audit](../../tests/native-tantivy/README.md#check-every-matching-score)
enumerated all seven ticket queries and all eight ordered queries,
including fuzzy prefix, phrases and an empty result. It used live
statistics on the clean index, then both live and physical statistics
after an isolated replacement, isolated deletion, 100 mixed commits
and compaction. All 27 binary streams matched their frozen 0.10 SHA-256
values. All three live streams survived compaction unchanged.

With both engines resolving equal scores by ascending ID, **all 207
canonical top-20 ID lists** matched. Scores and deeper rankings still
differed. Each reversal below is a pair of rows that the two engines
ranked in opposite orders, excluding ties in either engine. The first
column counts matches across all nine audits per corpus, so a row can
contribute more than once.

| Corpus | Matching ID/score pairs | Mixed live reversals | Mixed physical reversals | Compacted live reversals | Compacted strict pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K | 1,301,009 | 86 | 0 | 500,656 | 809,079,868 |
| 2M | 48,664,596 | 7,448,605 | 4,647 | 21,388 | 3,978,150,648,053 |
| 10M | 243,380,342 | 41,633,614 | 453,474 | 73,731 | 99,482,635,493,231 |

Physical statistics include obsolete versions on segments with
survivors. They reduced reversals against Tantivy before compaction.
On tickets, the maximum absolute difference after compaction was
0.01633. The [earlier analysis](performance-09.md#why-a-native-merge-changes-ticket-rankings)
explains how the native merge estimates token counts from field norms.

## Compatibility and recovery

**Upgrade all readers and writers before writing.** A guarded manifest
requires 0.11. The [cross-platform suite](../../tests/cross_platform.py)
checked that 0.10 refused read, append, compact and GC without changing
the guarded index. After full compaction removed the manifest extension,
0.10 read the fixture and its checkpoint again. Other format guards
can still prevent a downgrade. See [compatibility](../compatibility.md).

- The final workspace passed 2,281 tests from a fresh cache. The optimized
  engine and benchmark passed 1,572, plus four optional hard-limit and
  semantic tests. Check and lint passed with 22 project advisories.
- [Linux integration](../../checks.nix) checked 280 oracle pages, 140
  search/top pairs, recovery and CLI tools. Native and emulated migration
  tests passed. The two Linux targets exchanged indexes in both directions,
  including graph edits, manifest rollover and older passage catalogs.
- All 27 optional comparisons using the Tantivy 0.26.2 Python binding
  passed their assertions, including the two [documented JSON
  differences](../json-conformance.md#differences-checked-separately).
  A separate native Rust check matched 45 JSON phrases with two
  predicates and 243 scores and frequencies.
- [Stress tests](../stress.md) completed 500 rounds with three writers,
  12,000 batches, 8,000 concurrent reads and 501 compactions. All 1,060
  live rows matched at generation 12,502. Eight process kills exercised
  publication and recovery, including both sides of pack installation.
  These tests keep the kernel running and do not simulate power loss.
- An unchanged Blood consumer passed its integration suite and 69
  optimized tests on synthetic data. Four writer sequences crossed
  versions and architectures. All four builds agreed on sessions and
  metadata for 144 pages (576 cached reads), including rebuilds, edits
  and deletions. The cached reads preserved `CURRENT` and the segments.
- The generic static CLI grew from 5,697,616 to 5,828,752 bytes on
  Linux x86-64 and from 4,705,216 to 4,818,304 bytes on ARM64. ARM64
  ran under QEMU Cortex-A53. The [Nix target helper](../../nix/target.nix)
  evaluated 18 combinations of supported hosts, targets and optimization
  levels. Pinned nixpkgs rejects an Intel Mac build host.
- Blood emitted 213 LLVM modules per Mac target. Each digest matched
  the compiler manifest. Clang 21.1.8 compiled them and LLD linked
  diagnostic Mach-O libraries for macOS 15.0, with full LTO on Intel.
  The links allowed unresolved system symbols. We had no Apple SDK
  or macOS execution environment to check actual executables.

## Reproduce

1. Use the [native comparison guide](../../tests/native-tantivy/README.md#check-every-matching-score)
   with `replay=1`. Run `fixture=multi size=100000`, then `fixture=ordered`
   with `size=2000000` and `size=10000000`. The data call these `multi`,
   `ordered` and `large`. Use local 0.10 `24b1dac` and 0.11 `f3e0a94`
   (engine `210fb1b` plus the independent scanner and optional tests).
   The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-011.json) contain the full hashes. Build the
   comparator with the locked release profile, Rust 1.97.1 and Tantivy
   0.26.2. Tallyho used [static musl](../../bench.nix), generic CPU,
   Blood 0.0.23 from blood-nix v0.4.1, release optimization 3, LTO off.
   The 0.11 `updates`, `ranked` and `changes` binaries were byte-identical
   from the timed revision `fbb3618` through the final engine. `changes`
   also matched 0.10. The general benchmark changed; `control` and
   `final_control` keep its two separate series.
2. Start from copies of each clean 0.10 and native index. Pre-read
   every file before each timed process. For isolated edits follow the
   [single-change procedure](performance-09.md#repeat-a-single-change).
   To reproduce the request hashes, use `jq -cj` in place of `jq -c`
   for the update and read requests to omit the final newline.
   For fixed snapshots use `--json` and native `read` or `multi-read`,
   101 warm calls on tickets, 11 at 2M and five at 10M. Time the first
   four ordered probes and all seven ticket probes. Check the stream,
   replay request and score hashes. The native index can have a different
   segment breakdown on another build.
3. For the ten extra pairs, run this from the replay directory:

   ```sh
   jq -c '.queries = [{"limit":1,"tantivy_norms":true,"clauses":[
     {"field":"body","kind":"term","text":"absenttallyhoprobe"}
   ]}]' mixed > cheap
   ```

   This keeps all 100 batches. Use `cheap` as stdin to `updates-static`
   on fresh copies, reading the files once before each run. Use CPU 6
   and repeat the order 0.10, 0.11, 0.11, 0.10 five times. Check zero hits and
   compare `CURRENT` and every new file with the same version's mixed run.
4. For the traces, wrap `updates-static` on a fresh copy in
   `strace -f -s 0 --seccomp-bpf -T -ttt -o trace` with
   `-e trace=fsync,fdatasync,rename,renameat,renameat2,write,writev,pwrite64,pwritev,pwritev2`.
   End each commit at the directory sync following the `CURRENT` rename.
   Count returned bytes on file descriptors ≥3. Repeat in order 0.10,
   0.11, 0.11, 0.10. Tracing adds overhead. The width pilots changed
   `TAIL_FRAMES` on development builds; use disposable indexes.
5. The Intel Core Ultra 7 356H host ran x86-64 Linux 7.3.8 on Btrfs.
   Replay, trace and compaction processes used CPU 5; fixed reads used
   CPU 6. The address-space cap was 6,471,680 KiB per process. Other
   work ran concurrently. Shared cgroup full memory stalls reached
   0.30% of a mixed process interval, 0.19% during compaction, 4.00%
   in the controls and 4.72% in traces. Swap counters in the data
   include other workloads. Percentiles use nearest ranks within
   processes. These short runs cannot predict production tail latency.
