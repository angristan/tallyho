# Search and write latency in Tallyho 0.13

Keep a reader open for repeated searches. After 100 small updates to a
ten-million-document index, the median top-20 search for `quasar` fell
from **3.510 to 0.245 ms**. For `w0` it fell from **12.089 to 5.545 ms**.
The first top-only call on a new reader took 3.946 and 26.038 ms,
respectively. Both collectors reproduced the 0.12 IDs, rank order
and score bits in the [ranking checks](#ranking-checks).

For frequent small writes, a long-lived [buffered writer](../writer.md)
can skip a redundant compression pass and reuse the decoded manifest.
On the 10M fixture, the median buffered commit in memory fell from
**224 to 142 µs**. The [durable results](#write-latency) varied by run.
In ten pairs using the original direct-commit driver, commit p99 **rose
from 186 to 210 ms**. In six more pairs it was **10.5 → 10.6 ms**.
The median time for the full step, including reload and searches, fell
in all 16 pairs. File and directory syncs still accounted for nearly
all the longest instrumented waits.

[Timings, fingerprints and build IDs](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-013.json) ·
[How to repeat the measurements](#reproduce) ·
[Compatibility and recovery](#compatibility-and-recovery)

## Search on a fixed snapshot

Each query requests 20 hits. **Counted** returns the page and the exact
live count. **Top** returns the same ranked hits alone. We pre-read
each snapshot, opened a fresh reader per process and measured the
first call separately. We then timed 101 repetitions on tickets, 11 on
2M and five on 10M. The table gives the median of six process medians
in **ms**, 0.12 → 0.13. Each version went first three times.
The [host runs](#reproduce) used Blood 0.0.23 on both sides. A separate
[compiler comparison](#blood-0024) uses the new pin.

| Fixture | Query | Counted | Top |
| --- | --- | ---: | ---: |
| 10M, clean | `quasar` | 1.753 → 0.152 | 1.637 → 0.149 |
| 10M, clean | `w0` | 3.650 → 0.158 | 3.613 → 0.145 |
| 10M, updated | `quasar` | 3.463 → 0.303 | 3.510 → 0.245 |
| 10M, updated | `w0` | 12.332 → 5.741 | 12.089 → 5.545 |
| 10M, updated | rare OR | 6.311 → 4.070 | 6.499 → 4.150 |
| 10M, updated | common OR | 71.220 → 64.964 | 74.778 → 65.778 |
| 2M, updated | `quasar` | 0.216 → 0.109 | 0.210 → 0.109 |
| 2M, updated | `w0` | 1.659 → 0.564 | 1.290 → 0.414 |
| 2M, updated | common OR | 14.769 → 13.052 | 14.561 → 12.803 |
| 100K tickets, updated | `title:deploy` | 0.278 → 0.153 | 0.266 → 0.143 |
| 100K tickets, updated | `body:timeout` | 0.205 → 0.141 | 0.205 → 0.142 |
| 100K tickets, updated | filtered OR | 0.526 → 0.335 | 0.524 → 0.331 |

Updated means 100 commits, each replacing eight documents and deleting
two. The 10M index then had 9,999,800 live documents. `quasar` matched
103,282 and `w0` matched 9,683,707. The rare OR adds `nebula` and
`pulsar`; the common OR adds `w1`, `w2` and `w3`. The ticket OR
combines the two terms in the table. The filtered version requires
`repo=db`, `owner=a` and a timestamp from 50,000 to 99,999.

Both collectors improved in all six pairs for each of the six updated
single-term cases. Across all queries and collectors, 26 of 30 updated
medians fell, 16 of 30 clean medians fell and 8 of 14 medians after a
single ticket replacement fell. On clean tickets the unfiltered OR
slowed in every pair, from 0.196 to 0.204 ms counted and from 0.192 to
0.199 ms top-only. Opening the updated 10M snapshot took 36.370 →
37.946 ms. Opening and retaining a reader matters for short queries.

### First calls

A counted query can populate the tables the top-only collector will
use. To isolate the first use of each collector, we ran one query per
process, balancing binary order and timing each collector first with
[`top_first`](../benchmark.md#standalone-tallyho-reader). Here are
the six-pair medians in **ms**, excluding open time.

| 10M | Counted first | Top first |
| --- | ---: | ---: |
| Clean `quasar` | 3.034 → 3.258 | 3.159 → 3.151 |
| Clean `w0` | 4.188 → 3.021 | 3.991 → 2.940 |
| Updated `quasar` | 5.624 → 3.928 | 5.815 → 3.946 |
| Updated `w0` | 28.244 → 26.587 | 27.935 → 26.038 |

The first counted `quasar` on clean data got slower in five of six
pairs. Including the open in each trial, its median rose from 12.879 to
14.252 ms. For updated `w0`, open plus the first counted call rose from
67.101 to 68.083 ms; open plus the first top-only call fell from 68.032
to 65.771 ms. The 84 fixed-snapshot and 96 first-call processes used
52.20 CPU seconds in 53.71 elapsed process seconds, with no major page
faults. These are fresh readers on a warm filesystem.

### Where the time went

On a separate instrumented 0.12 build, a warm counted `w0` after
updates took 15.37 ms. Resolving live frequencies took 8.95 ms and
processing [impact summaries](../impact.md) took 5.90 ms. Summaries let
the collector skip 75,762 primary blocks across all 200 base ranges.
It still scored 80,136 rows. The posting lists described 51,528,221
bytes. `quasar` averaged about 515 postings per base
segment, below the 4,096 needed for an impact summary.

Three changes address those costs:

- The [reader](../../tallyho/ordered_visibility.blood) can remember
  64 live document frequencies per eligible segment. Each atomic slot
  stores the term ordinal, count and an optional minimum field length.
  A collision can force another scan. A reload clears visibility data
  for affected segments. Checks of immutable positions survive.
- If every frequency is one, a complete scan of a paged list can
  record its shortest visible field. The [collector](../../tallyho/ordered_search.blood)
  computes a bound using the **current** BM25 settings. Once the heap
  is full, a later disjoint range can lose even on a tie, because all
  its IDs come later. Overlapping edits still compete by ID.
- For each [impact summary](../../tallyho/impact.blood) the reader can
  cache the smallest live count across truncated groups.
  The reader checks the CRC and score boundaries again. Within each
  group it reuses scores for equal lengths and stops when the rest of
  the group cannot win.

These tables add up to 512 bytes for live terms and 256 bytes for
summaries per eligible segment, excluding allocation overhead. Position
checks cost up to 4 KiB and now also work on fully visible paged
ranges. Cached counts include zero. Oversized counts go uncached.
Readers store no query results and write no extra files.

On the instrumented final build, warm `w0` after edits scored 344
rows with either collector. We timed `list_bytes` inside the live
frequency check separately. It checks bounds, reads the posting
bytes and verifies the primary CRC. Each call to top-only search
checked 51,525,421 bytes here. Across 54 warm calls this accounted
for **86.6%** of elapsed search time. Its median was 4.208 ms within
a median 4.823 ms search. For `quasar` the same check covered 331,679
bytes and took 8.7% of the time. This probe includes memory access
and the other work in `list_bytes`; it cannot isolate CRC arithmetic.

Clean ranges can use immutable impact summaries directly. On edited
indexes the reader still checks each primary list needed for visibility,
even on unaffected ranges. It verifies the summary CRC on every access.
These checks explain much of the remaining cost for `w0` after edits.

We also tried a vectorized length check. Over eight pairs it raised
the first updated `w0` time from 25.931 to 30.123 ms counted and from
25.936 to 30.064 ms top-only. We left it out.

### Native Tantivy

We rebuilt the [Rust comparator](../../tests/native-tantivy/README.md)
with Tantivy 0.26.2. We ran all six orders of the three binaries
against the same synthetic documents and mutations. Here each cell
is **counted / top**, in ms, after 100 commits. This is a separate
series from the two-engine comparison above.

| Fixture and query | 0.12 | 0.13 | Tantivy |
| --- | ---: | ---: | ---: |
| 10M `quasar` | 3.848 / 3.757 | 0.376 / 0.261 | 1.410 / 0.799 |
| 10M `w0` | 13.034 / 12.800 | 6.133 / 6.386 | 29.723 / 0.874 |
| 10M rare OR | 6.593 / 6.597 | 4.293 / 4.242 | 3.320 / 3.926 |
| 10M common OR | 71.292 / 72.193 | 65.663 / 67.563 | 124.639 / 272.955 |
| 2M `w0` | 2.195 / 2.172 | 0.829 / 0.451 | 6.124 / 0.477 |
| 100K `title:deploy` | 0.283 / 0.270 | 0.154 / 0.143 | 0.143 / 0.122 |
| 100K filtered OR | 0.551 / 0.542 | 0.352 / 0.343 | 1.050 / 1.041 |

The common 10M term shows why the collector matters: Tallyho 0.13
was faster when counting, while Tantivy returned the top hits alone
about 7.3 times faster. Tallyho includes planning and returning IDs.
Tantivy constructs the query and collectors and resolves stored IDs
outside its timer. The updated 10M snapshots held 300 Tallyho segments
and 104 Tantivy segments. All counts matched. Each engine reproduced
its own ordered results. The engines can [rank differently](performance-012.md#where-tantivy-rankings-differ).

Across all three fixtures, the 108 processes recorded 790 major page
faults, 706 on the updated 10M Tantivy runs. We repeated all six orders
with only the two 10M terms and 17 warm calls per term and collector.
Those 18 processes recorded 24 major faults. Absolute times changed,
but the same engine led each comparison.

| Updated 10M, counted / top in ms | 0.12 | 0.13 | Tantivy |
| --- | ---: | ---: | ---: |
| `quasar` | 1.589 / 1.347 | 0.227 / 0.219 | 0.505 / 0.392 |
| `w0` | 10.341 / 10.567 | 4.809 / 4.661 | 32.078 / 0.768 |

### Ranking checks

The [ranking driver](../../tests/ranked.blood) checks each ID against
an independent membership mask and each returned page against the
full score vector. It compares IDs, order and score bits across
collectors. On **each** compiler, the 72 score streams reproduced
the [0.12 SHA-256 values](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-012.json) across 552 query lists
and 782,258,218 matches. Those totals include repeated queries with
different scoring settings. The five snapshots per fixture were clean,
one replacement, one deletion, 100 commits and full compaction.
We included every control except the Tantivy token-total overrides.
Default scoring remains double precision.

## Write latency

The [0.12 comparison](performance-012.md#ten-pairs-of-mixed-runs-at-10m)
found that 10M direct commit p99 rose from 51.73 ms on 0.11 to 248.60 ms
on 0.12. All ten pairs got worse. We checked both historical binaries
against their recorded SHA-256 digests and repeated the workload eight
times per version. We then built the final engine with the **same 0.12
driver** and ran ten more pairs. These runs used no I/O instrumentation
or syscall tracing. Each row pools 100 commits per process. Latencies
are nearest ranks in **ms**.

| Series | Version | p50 | p99 | Maximum | Over 100 ms | Total, s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Historical, ten pairs | 0.11 | 10.098 | 51.731 | 754.044 | 2 | 14.75 |
| | 0.12 | 10.576 | 248.600 | 4,854.369 | 12 | 30.85 |
| Same binaries, eight new pairs | 0.11 | 6.596 | 18.105 | 29.218 | 0 | 5.77 |
| | 0.12 | 6.576 | 17.304 | 427.887 | 2 | 6.20 |
| Final engine, ten pairs | 0.12 | 6.224 | 185.846 | 2,200.589 | 13 | 20.82 |
| | 0.13 | 6.492 | 209.836 | 1,967.261 | 15 | 22.18 |

The historical difference did not repeat at its original magnitude.
In the final series, 0.13 had a lower within-run p99 in four of ten
pairs. Both versions had three commits over a second. A run's p99 is
its second-slowest commit; the pooled p99 is the eleventh-slowest of
1,000. The individual stalls matter more than the small shift in the
median. The figures give no reliable reduction in direct commit latency.

The **whole step** adds reload and all four queries with each collector
to the commit timer. Its median improved in ten of ten final pairs,
194.333 → 165.126 ms pooled. Its pooled p99 rose slightly, 368.342 →
371.104 ms. The sum of the 1,000 steps fell from 204.74 to 177.29 s.
Total elapsed process time fell from 207 to 179 seconds.
The baseline incurred 428 major page faults, 427 in one process; the
candidate incurred one. The machine was shared and some runs overlapped
compiler checks in a VM. Process counters cannot attribute a stall to
an individual operation.

After stopping the VM, we ran six more pairs in balanced order with
the same binaries, fixtures and CPU affinity. Neither version incurred
a major fault or a write above 100 ms. Direct commit p50 was **6.412 →
6.305 ms**, p99 **10.467 → 10.629 ms** and maximum **12.922 → 16.422 ms**.
Each version won three pairs at p99. Across the 600 commits per version,
total commit time was 3.69 → 3.65 s.

The full step improved in all six pairs at both p50 and p99. Pooled
p50 fell from 181.837 to 154.940 ms and p99 from 194.695 to 168.417 ms.
We kept this series separate because the system load changed. Stopping
the VM coincided with shorter waits for both versions; the comparison
does not establish why the earlier stalls happened.

### Compression and syncs

The direct path already encoded the manifest once per commit. To test
the cost of compression we ran three builds of **0.12** in all six
orders on 10M. One used normal level-1 zlib, one always wrote raw
frames and one compressed the frames but wrote them raw. Every run
used the same mixed queries. `--io` timed lock acquisition, file syncs
and directory syncs. The residual subtracts those durations from each
write and includes filesystem work, scheduling and measurement overhead.

| 600 commits per build | Bytes per 100 | Residual p50, ms | Commit p99, ms | Max, ms | Time in syncs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compressed | 621,330 | 0.522 | 12.207 | 44.508 | 92.1% |
| Raw | 3,184,622 | 0.484 | 13.803 | 56.839 | 92.5% |
| Compress, then discard | 3,184,622 | 0.566 | 11.406 | 64.525 | 91.8% |

Computing the discarded result raised the median residual by 82 µs
on the same raw output. The long stalls did not occur in this series.
It cannot show whether compressed output changes the probability of a
slow sync. We kept [0.12 compression](../format-v3.md#inline-frames-and-packs).

A separate experiment read Btrfs transaction counters and system pressure
before and after each commit, outside the write timer. We ran 0.11,
0.12 and the final engine in all six orders with the same instrumented
driver. Here are the 600 commits per version, again at 10M.

| Version | Commit p50 / p99 / max, ms | Residual p99, ms | Time in syncs | Writes over 100 ms |
| --- | ---: | ---: | ---: | ---: |
| 0.11 | 5.540 / 186.045 / 726.039 | 0.968 | 95.7% | 9 |
| 0.12 | 5.747 / 43.665 / 247.310 | 1.019 | 91.8% | 3 |
| 0.13 | 6.042 / 64.342 / 4,538.540 | 0.919 | 97.5% | 6 |

The longest 0.13 write was step 62. File sync alone took 4,534.751 ms.
The filesystem reported a transaction already active for 149 ms at
the start and a completed 4,668 ms transaction by the end. Yet a
1,311.690 ms spill had no observed full transaction. Only four writes
per version overlapped a visible transaction. The counters cover the
whole filesystem and cannot identify the cause of an individual stall.
Syncs took 7.959 of 7.963 seconds across the six slow 0.13 writes.
On 0.12 one residual reached 93.097 ms.

### Buffered writes

The [writer](../../tallyho/writer.blood) checks the escaped JSON header
against the manifest budget before staging. Previously this also cloned
and compressed the old inline run. The header has its own budget, so
the writer can check it alone and seal the complete manifest during
installation. In a separate diagnostic, median preflight cost fell
from 62.80 to 2.86 µs on 10M, and from 129.26 to 1.09 µs on tickets.

After a successful inline commit the writer keeps up to 32 KiB of
`CURRENT`. It rereads the file under the exclusive lease. Byte equality
lets it reuse the decoded base. Different bytes go through normal
decoding, integrity and generation checks. A failed publication keeps
the pending mutations. After `Uncertain`, reopen and check the
checkpoint before retrying. See [transactions](../transactions.md).

We timed the public calls on `std.sys.MemFs` to remove storage waits.
A process ran 15 independent replays, starting each with `LOCK` and
`CURRENT`. Each replay compared the final manifest and all new segments
byte for byte with the durable publication. We discarded the first pass,
then pooled 8,400 commits per cell across six processes. Each timed
buffered operation includes eight upserts, two deletions and publication.

| Fixture | Path | Median, µs | p99, µs |
| --- | --- | ---: | ---: |
| 10M | Direct | 158.12 → 170.47 | 249.285 → 276.084 |
| 10M | Buffered | 223.90 → 141.83 | 381.846 → 219.492 |
| 100K tickets | Direct | 282.21 → 278.87 | 446.135 → 443.087 |
| 100K tickets | Buffered | 424.60 → 224.97 | 716.134 → 369.125 |

Buffered medians fell in every pair on both fixtures. Direct 10M
medians rose in five pairs. An earlier series that seeded only
`CURRENT` gave 172.24 → 169.39 µs for direct 10M. It included creating
`LOCK` in the first direct commit while the buffered writer had already
opened the lock. The table uses the corrected setup.

### Durable replays

These runs used six balanced pairs per case and `--io`. A cheap
replay looks up a missing term after every commit. A mixed replay
runs both single terms and both OR queries. Every step uses both
collectors. Times are **ms**, 0.12 → 0.13.

| Fixture and path | Commit p50 | Commit p99 | Maximum | Residual p50 |
| --- | ---: | ---: | ---: | ---: |
| 100K cheap, buffered | 3.421 → 3.181 | 10.443 → 7.608 | 18.890 → 94.083 | 0.630 → 0.410 |
| 10M cheap, buffered | 3.440 → 3.352 | 8.998 → 8.079 | 31.729 → 13.068 | 0.467 → 0.340 |
| 2M mixed, direct | 4.336 → 4.151 | 13.651 → 11.115 | 292.115 → 311.169 | 0.611 → 0.666 |
| 2M mixed, buffered | 4.445 → 4.015 | 18.506 → 17.106 | 190.969 → 75.587 | 0.733 → 0.543 |
| 10M mixed, direct | 6.060 → 6.228 | 37.926 → 28.666 | 167.533 → 50.805 | 0.613 → 0.574 |
| 10M mixed, buffered | 6.374 → 6.660 | 393.348 → 61.591 | 2,520.440 → 226.813 | 0.663 → 0.577 |

The large buffered p99 change came with 17 slow baseline writes.
Syncs accounted for 11.066 of their 11.080 seconds. In the other
direction, the slowest 0.13 ticket commit spent 92.088 ms in file
sync. The savings in memory are much smaller than these waits.

On 10M, the median full step fell from 192.542 to 159.316 ms direct
and from 193.360 to 164.238 ms buffered. The direct counted `quasar`
after each reload took 3.741 → 1.040 ms; the following top-only call
took 3.457 → 0.442 ms. The reload itself took 1.154 → 1.129 ms.
This workload benefits from retaining checks on unaffected segments.

We repeated the cheap workload with the final driver, rotating the
two engines and both write paths through each position twice. Each
cell covers 800 commits. In both buffered cases the residual fell.
On 10M the durable p99 moved in the opposite direction from the
earlier six pairs. These processes recorded 2,097 major faults on
10M and 12 on tickets.

| Cheap workload, ms | Commit p50 | Commit p99 | Residual p50 |
| --- | ---: | ---: | ---: |
| 100K direct | 3.214 → 3.246 | 8.123 → 11.443 | 0.470 → 0.471 |
| 100K buffered | 3.473 → 3.156 | 11.690 → 8.069 | 0.669 → 0.415 |
| 10M direct | 3.196 → 3.236 | 6.545 → 7.712 | 0.351 → 0.355 |
| 10M buffered | 3.247 → 3.262 | 6.670 → 9.268 | 0.424 → 0.316 |

### Publication checks

In each measured replay the manifest matched the expected encoding
and every new immutable pack matched byte for byte. The compressed
10M schedule wrote 621,330 bytes in 100 commits, including four packs
at steps 25, 49, 73 and 97. The 2M and ticket schedules wrote 557,771
and 1,124,502 bytes. These are application bytes before any filesystem
compression or write amplification.

Separate `strace` runs on 10M verified both direct and buffered paths:
each publication issued a write, file sync, rename and directory sync
in order. Spill steps did this twice, pack first. Each replay had 104
file syncs and 104 directory syncs. The writer still uses `.Stable`.
Dropping the file sync could publish incomplete bytes; dropping the
directory sync would leave the rename without its durability guarantee.

## Blood 0.0.24

For the [new compiler](https://github.com/anomalyco/blood/releases/tag/v0.0.24)
we used 0.12 with just the ownership fixes as the baseline and the same
0.13 drivers on both sides. Both ran in the same offline x86-64 VM.
The following times are medians of six process medians in **µs**.
Each process used the updated snapshot and only the two single terms.
We ran 21 repetitions per ticket term and nine per 10M term.

| Query | Counted, counted first | Top, counted first | Top, top first |
| --- | ---: | ---: | ---: |
| 100K `title:deploy` | 202.67 → 111.63 | 200.85 → 109.76 | 203.79 → 110.28 |
| 100K `body:timeout` | 157.66 → 112.64 | 156.56 → 111.50 | 158.01 → 111.33 |
| 10M `quasar` | 2,176.33 → 166.72 | 1,836.75 → 166.52 | 2,047.23 → 170.73 |
| 10M `w0` | 8,145.68 → 4,835.87 | 8,168.45 → 4,684.21 | 8,068.40 → 4,810.09 |

Running top-only first still produced the warm gains. In memory, the
buffered 10M median fell from 205.40 to 126.40 µs and the ticket median
from 396.88 to 212.64 µs. Direct calls were close: 137.23 → 137.18 µs
and 259.38 → 259.56 µs. These are medians of **process** medians. The
host memory table pools the individual commits. The guest recorded
17,664 major faults across the search and memory subprocesses. It used
a shared filesystem for the input snapshots. Compare builds within the
VM; these figures cannot isolate the effect of the compiler change.

## Compatibility and recovery

Tallyho 0.13 and 0.12 exchanged indexes in both directions. The
[previous upgrade rules](../compatibility.md) still apply to older
readers, including the 0.11 refusal of compressed `CURRENT`. The pin
uses [grisetio/blood-nix v0.5.0](https://github.com/grisetio/blood-nix/tree/57c3a3ced87622d27cf8a864cbf43902edcd36b0)
and the matching standard library. The following checks ran offline.

- **Engine.** Blood 0.0.24 passed 2,362 workspace tests, 1,620 optimized
  engine and benchmark tests and four optional limit and semantic
  tests. These suites overlap. Verdict caching was disabled. Check and
  lint completed with 22 advisory lines. All four standalone update
  driver tests passed. The fixed pages, mutation masks and memory
  replays matched the controls.
- **Linux.** The static CLI was 5,869,976 bytes on x86-64 and 4,822,744
  bytes on ARM64. Both passed ELF checks and had no Nix store references.
  The native CLI passed 280 oracle pages, 140 expression search/top
  pairs, recovery, CLI tools and migration. Native x86-64 and ARM64
  under QEMU [exchanged indexes](../../tests/cross_platform.py) in
  both directions. This gives no physical ARM performance measurement.
- **Recovery.** The [stress suite](../stress.md) completed 500 rounds
  with three writers, 12,000 batches, 8,000 concurrent reads and 501
  compactions. All 1,060 live rows matched at generation 12,502.
  Ten process kills covered staged and direct writes, inline runs and
  pack spills. Five corruption cases passed. The kernel stayed up;
  these tests cannot simulate all power failures.
- **Tantivy.** All 27 optional Python comparisons passed, including
  checks for [known JSON differences](../json-conformance.md#differences-checked-separately).
  The locked Rust project passed 13 tests. Its JSON probe matched
  243 scores and frequencies for 45 phrases and two predicates.
- **Consumer.** The unchanged Blood fast-resume application passed
  69 optimized tests and its synthetic integration checks with the
  new engine. The VM's cleanup command initially failed on read-only
  copies of dependency files after the last check. We removed those
  copies separately and verified cleanup.
- **macOS.** We evaluated the [target helper](../../nix/target.nix) for
  18 Linux and macOS combinations of host, target and optimization.
  Pinned nixpkgs rejects Intel Mac build hosts. For each Mac target,
  217 LLVM modules matched the compiler manifest. Clang and LLD produced
  diagnostic Mach-O libraries for macOS 15.0, with full LTO on Intel.
  Each link allowed 73 unresolved imports. Linking and running an
  executable still require an Apple SDK and a Mac.

## Reproduce

The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/performance-013.json) identify the local revisions, driver and
executable hashes, inputs, run order and units. Arrays use the column
order in `format`. The main comparisons use the `fixed-*`, `cold-large`,
`tantivy-*`, `singles-large`, `final-direct`, `matched-*-{ordered,large}`,
`buffered-*`, `quick-*`, `after-vm`, `locked-mem` and `triple-direct`
series. Keep the series separate. The data also retain intermediate
and rejected experiments.

1. **Build.** Use the [benchmark recipe](../../bench.nix) in a disposable
   source tree with trusted local inputs. We tested the release commands
   from the Nix recipes, with `BLOOD_CPU=generic`, `--opt 3`, static
   musl and LTO off. The host comparisons used Blood 0.0.23 from
   [blood-nix v0.4.1](https://github.com/grisetio/blood-nix/tree/2fc168fc7611d011ecacc20c7e6a6d3ed063c89d)
   to match the historical executables. The offline VM used the new
   pin. The native reference used Rust 1.99.1 and the unchanged
   [lockfile](../../tests/native-tantivy/Cargo.lock) in release mode.

   To build both search engines with the current pin and the same
   benchmark, run this from the repository root in Bash. Use `f6f1710`
   for the 0.12 engine with compiler fixes and current drivers. Use
   `52ed8d5` for the final 0.13 engine. The builds below need both
   commits in the local repository.

   ```bash
   (
   set -euo pipefail
   umask 077
   work=$(mktemp -d)
   trap 'rm -rf -- "$work"' EXIT
   for rev in f6f1710 52ed8d5; do
     mkdir "$work/$rev"
     git archive "$rev" | tar -xf - -C "$work/$rev"
     for driver in bench updates ranked; do
       opts=()
       if [[ $driver != bench ]]; then opts=(--argstr driver "$driver"); fi
       out=$(nix-build --no-out-link bench.nix --arg src "$work/$rev" "${opts[@]}")
       sha256sum "$out/bin/$driver-static"
     done
   done
   )
   ```

   For the host comparison, use `80bcbc5` for the build recipes and
   the 0.12 engine. Use the same `bench/` from `52ed8d5` in both source
   trees for `fixed12` and `fixed13`. `bench.nix` takes an optional
   driver's source from **the recipe checkout**. Keep the original
   `tests/updates.blood` for `final-direct`. For `--writer`, `--io`
   and `--memory`, copy `tests/updates.blood` from `52ed8d5` into the
   disposable recipe tree. The `ios` binaries predate the final changes
   to memory replay. Their durable timing functions are the same.
   With the drivers used for timing, rebuilding the signed engine
   reproduced `fixed13`, `stream13` and `ios13` byte for byte.

2. **Generate the fixtures.** Use the [full ranking example](../../tests/native-tantivy/README.md#check-every-matching-score)
   with `replay=1`. Run `fixture=multi size=100000`, then
   `fixture=ordered` with `size=2000000` and `size=10000000` (`multi`,
   `ordered` and `large` in the data). Use the 0.12 benchmark to build
   the clean Tallyho snapshot. Copy it before applying mutations.
   Run the additional commands inside the example's subshell, before
   compaction or cleanup. Generate `read` and `cheap` with the
   [0.12 commands](performance-012.md#reproduce).
   Use 101, 11 and 5 repetitions respectively. The 100 mutations,
   membership counts, input hashes and all five Tallyho manifests
   matched the earlier fixtures. Use [the single-edit recipe](performance-09.md#repeat-a-single-change)
   for the isolated replacement and deletion. Keep each mask with
   its own snapshot and live ID file.

3. **Measure search.** Pass `read` to `bench-static --json INDEX` or
   `native-tantivy read INDEX` (`multi-read` for tickets). Run the
   clean and updated snapshots in separate processes. The focused
   comparison used just the first two queries and 17 repetitions.
   For independent first calls, run this inside the fixture subshell
   with `index` set to the snapshot and `bench` to the build output:

   ```bash
   for i in 0 1; do
     for top in true false; do
       jq -cj --argjson i "$i" --argjson top "$top" \
         '.queries=[.queries[$i]] | .repeats=5 | .top_first=$top' \
         "$work/read" | "$bench/bin/bench-static" --json "$index"
     done
   done
   ```

   Compare each `first_ns` only when `first_cold` is true for that
   collector. For warm calls take the median across process `p50_ns`
   values. Run the [ranking controls](performance-012.md#complete-rankings) and compare
   the SHA-256 of each binary stream with `scores_sha256` for the
   corresponding fixture, snapshot and scoring settings.

4. **Measure writes.** Use a fresh writable reflink of the clean
   index per durable process. `updates-static ROOT < mixed` runs
   direct commits. Add `--writer` for buffered writes and `--io`
   to record counters. For `--memory` keep separate clean and updated
   directories and use [the driver instructions](../../tests/native-tantivy/README.md#measure-a-tallyho-writer).
   Collect `write_ns` for `phase == "commit"`; exclude the opening
   probe. For a full step sum `write_ns`, `reload_ns` and every
   `counted_ns` and `top_ns` within the step before taking percentiles.

   The compression controls replaced the result of `compress_tail`
   inside `seal_manifest` with an empty vector. The discard variant
   called the compressor first and checked the result against the run
   limit. The pressure variants read `commit_stats` from the Btrfs
   filesystem and `/proc/pressure/{io,memory}` on both sides of
   `write_step`. The diagnostic search builds timed sections of
   `ordered_query` and `ordered_frequency`. These probes were local
   experiments; the optional driver has no dependency on Btrfs.
   To check the publication sequence separately, trace the cheap
   replay and group index operations by exclusive lock acquisition.
   Here `root` is a fresh writable copy, and `updates` is the path
   to `updates-static`. Add `--writer` after `--io` for buffered writes.

   ```bash
   strace -f -qq -s 0 -yy -ttt -T \
     -e trace=write,writev,fsync,fdatasync,rename,renameat,renameat2,flock \
     -o "$work/trace" "$updates" "$root" --io < "$work/cheap"
   ```

The host was an Intel Core Ultra 7 356H running x86-64 Linux 7.3.8 on
Btrfs. We pinned fixed reads to logical CPU 6, durable replays to CPU 5,
and memory replays and syscall traces to CPU 9. We pre-read each fixed
or durable snapshot. The process address-space limit was 6,471,680 KiB.
Treat each process as a trial. Repetitions share caches, successive
commits share state and slow syncs on a shared filesystem can cluster.

### Earlier experiments in the data

`reader-*`, `matched-direct` without a size suffix and `pressure-direct`
used intermediate search builds. The ten-pair `matched-direct` p99
was 41.036 → 41.204 ms. Both versions stalled for over a second.
`isolated-*` on the ordered indexes separated compiler compatibility,
live counts and impact pruning. `unit-*`, `first-*`, `select2-*`,
`sep-*` and `narrow-*` compare ways to find and use a length bound.
`fresh-mem` checked only the final manifest. `verified-mem` added all
new files. The earlier `memcache2` and `wdiag` controls timed the
preflight and base-reuse changes separately. The final direct and
buffered comparisons use the same optimized engine for each version.
