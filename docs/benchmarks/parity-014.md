# Tallyho 0.14 and Tantivy: search time and ranking agreement

[Times, score fingerprints and audit counts](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-014.json) ·
[Complete rankings](#complete-rankings) · [Reproduce](#reproduce)

Changing how Tallyho rounds single-precision IDF removed
**44,594 strict rank reversals** on the 10M collection. All five
snapshots then had zero reversals in either clause order. Compacted
tickets still had **500,692** in each order until we supplied exact
token totals to the reference scorer.

## Warm single-term searches

This first series uses a development build with the scoring changes
from `2ed180a`, before the subsequent collector changes. The executable
hash is recorded as `bench-a8` in the data. Use the
[final comparison](#final-comparison) for the integrated engine.

Each cell gives **counted / top-only in milliseconds**, limit 20.
Counted returns the page and the exact number of matches. The cached
column changes only the top-only call; its counted value is a separate
measurement of ordinary `search`. Both Tallyho versions used live
statistics, bucketed lengths and double precision. The single-precision
audit below ran separately.

| Snapshot | Term | 0.13 | 0.14 default | 0.14 cached | Tantivy 0.26.2 |
| --- | --- | ---: | ---: | ---: | ---: |
| 2M clean | `quasar` | 0.0215 / 0.0209 | 0.0208 / 0.0202 | 0.0203 / 0.0202 | 0.0547 / 0.0471 |
| | `w0` | 0.0233 / 0.0229 | 0.0191 / 0.0190 | 0.0189 / 0.0188 | 3.7709 / 0.2428 |
| 2M updated | `quasar` | 0.0693 / 0.0679 | 0.0651 / 0.0645 | 0.0651 / 0.0646 | 0.1120 / 0.0976 |
| | `w0` | 0.2893 / 0.2698 | 0.2843 / 0.2652 | 0.2837 / 0.0433 | 4.2950 / 0.2942 |
| 10M clean | `quasar` | 0.0845 / 0.0828 | 0.0817 / 0.0805 | 0.0813 / 0.0809 | 0.2529 / 0.1989 |
| | `w0` | 0.0870 / 0.0854 | 0.0818 / 0.0804 | 0.0816 / 0.0802 | 18.5870 / 0.4534 |
| 10M updated | `quasar` | 0.1393 / 0.1349 | 0.1337 / 0.1295 | 0.1326 / 0.1306 | 0.3603 / 0.2627 |
| | `w0` | 2.9164 / 2.9487 | 2.9114 / 2.9052 | 2.9028 / 0.1045 | 20.7836 / 0.5102 |

Each value is the median of eight process medians, 17 warm calls
per collector after a separate initial call. Each process opened once,
ran `quasar` then `w0`, counted first for each. The four modes rotated
one place per round. On updated 10M, `quasar` matched 103,282 rows
and `w0` matched 9,683,707. The eight cached `w0` process medians
ranged from 104,326 to 105,901 ns.

The [Rust driver](../../tests/native-tantivy/src/main.rs) prepares
queries and collectors and resolves stored IDs outside the timer.
Tallyho includes planning and returning IDs. The updated 10M indexes
had 300 Tallyho segments and 104 Tantivy segments. All counts agreed.
Tallyho reproduced the same hits, scores and order across modes.
The ordinary engines break ties differently and use different scoring
settings. Across both sizes, snapshots and collectors, **none of 64
paired `quasar` pages shared an ID**. For `w0`, 48 pairs shared all
20 IDs and 16 shared 19.

### Why the top pages differed

All the differences in ID sets on these single-term pages occurred
at tied cutoffs. In a separate check, we raised the limit to 10,000
for each term. At rank 20, both engines had the same IDs above the
cutoff and the same IDs tied at it. Grouping by score within each
engine also gave the same ordered groups of IDs down to that point.
The numerical scores themselves differed.

| Snapshot | `quasar` above / tied | `w0` above / tied |
| --- | ---: | ---: |
| 2M, clean and updated | 0 / 496 | 19 / 4 |
| 10M, clean | 0 / 2,541 | 19 / 1 |
| 10M, updated | 0 / 2,540 | 19 / 1 |

On updated 10M, for example, the engines chose disjoint groups of
20 from the **same 2,540 highest-scoring rows** for `quasar`.
Every `w0` page at 2M had to choose one of four tied IDs for its last
slot. We checked each timed page against its engine's scores and
verified that Tallyho selected tied IDs in ascending order. See
`cutoff_checks` in the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-014.json) for group fingerprints.

### First use and deeper pages

After edits, the default collectors still check the primary posting
list's CRC. For an eligible unfiltered term, the [cached collector](../impact.md#reusing-a-validated-summary)
can reuse a validated live count and skip that read if the summary
covers the page. It checks the summary CRC and score cutoff each time.
Damage to skipped bytes can escape detection until primary access or
`verify`. A visibility change clears that segment's cached values.

We ran `w0` alone on each updated index, rotating the three Tallyho
modes over six rounds per collector order. These are medians in **ms**
when top-only ran first. The first call excludes open; filesystem
caches could already be warm. The warm column uses five more calls.

| Snapshot | First top, 0.13 | First top, 0.14 | First top, cached | Warm top, cached |
| --- | ---: | ---: | ---: | ---: |
| 2M | 2.850 | 2.875 | 2.850 | 0.0445 |
| 10M | 16.670 | 16.514 | 16.564 | 0.1167 |

With counting first, warm cached top-only took 0.0437 and 0.1091 ms.
The summary retains at most 32 rows per frequency group. Beyond that
limit the [single-term scan](../../tallyho/ordered_search.blood) can
score mixed frequencies while decoding gaps. On updated 10M, three
rotations with three warm calls per limit gave these **top-only ms**:

| Limit | 0.13 | 0.14 default | 0.14 cached |
| ---: | ---: | ---: | ---: |
| 32 | 3.683 | 3.163 | 0.397 |
| 33 | 57.757 | 20.517 | 20.600 |
| 100 | 57.867 | 20.565 | 20.702 |

### Regressions in the first build

In six alternating pairs on clean and updated snapshots, 37 of 60
default search medians fell and 23 rose. The common OR (`w0` through
`w3`) took longer in **47 of 48 pairs**. All eight medians rose across
the two sizes, snapshots and collectors. On updated 10M it went from
44.209 to 46.934 ms counted and 44.159 to 47.000 ms top-only. Clean
100K `title:deploy` also slowed in all six pairs: 35.99 → 49.87 µs
counted and 35.87 → 49.95 µs top-only.
This series used seven ticket queries and four ordered queries, with
no cached or native arm.

### Choosing the collector

We kept the [single-position shortcut](../../tallyho/ordered_table.blood)
for blocks whose position dictionary has a single entry. Every
posting uses that entry, so the reader skips code tracking. It still
checks the position against each document length and verifies block
boundaries. For a broad OR, the
[ordered collector](../../tallyho/ordered_search.blood) marks absent
rows with negative zero. A match with a very small boost can score
positive zero. Summing four sign bits in parallel distinguishes the
two cases. The collector offers potential winners in row order and
rechecks their signs, including while the heap has a negative floor.

We tried a shortcut for groups of four positive scores. It saved time
on the common OR but cost up to 45% top-only and 47% counted on
other term combinations. In a separate clean 2M run, the selected
sign-bit sum took 7.918 ms top-only versus 8.448 ms on 0.13, 7.997 ms
for the positive shortcut and 8.301 ms for a mask and population count.
Across 12 requests on clean and updated 2M, its largest top-only
increase was 1.0%. The requests included repeated terms, mixed boosts
and the smallest positive binary64 boost. All counts, IDs, order and
score bits matched.

A second CPU check gave 60.693 → 59.526 ms on updated 10M for the
four-term OR and 55.085 → 50.980 µs on clean tickets for `title:deploy`.
These are development measurements on logical CPU 10. The four-way
comparison on 2M used CPU 1. Both rotated the four versions twice.

## Final comparison

We repeated the same host comparisons at `0844e19`. Both runs and
the wider host comparison below overlapped other work in a VM.
Of 1,422 major page faults on the first run, 1,386
came from Tantivy and 36 from 0.13, all in the first round on each
affected fixture. The counters cover entire processes. We kept those
measurements and repeated the series after adding a warm-up process
per mode before each block. This repeat recorded no major faults.
Both used Blood 0.0.23 on logical CPU 1 of a shared Intel Core Ultra 7
356H. We also [built both engines with Blood 0.0.24](validation-014.md)
in an offline Linux VM. Compare versions **within a row**.

On **updated 10M**, limit 20, cells give counted / top-only **ms**.
The cached column gives only top-only time. The ordinary `quasar`
pages still shared no IDs with native Tantivy. See
[the ranking comparison](#complete-rankings) for matched settings.

| Run | Term | 0.13 | 0.14 default | 0.14 cached | Tantivy |
| --- | --- | ---: | ---: | ---: | ---: |
| First host run | `quasar` | 0.1400 / 0.1353 | 0.1358 / 0.1316 | 0.1327 | 0.3762 / 0.2626 |
| First host run | `w0` | 3.370 / 3.294 | 3.332 / 3.261 | 0.1021 | 21.573 / 0.5221 |
| Warm repeat | `quasar` | 0.1368 / 0.1349 | 0.1317 / 0.1302 | 0.1312 | 0.3401 / 0.2549 |
| Warm repeat | `w0` | 2.801 / 2.794 | 2.855 / 2.788 | 0.1028 | 21.130 / 0.5113 |
| VM | `quasar` | 0.1676 / 0.1634 | 0.1666 / 0.1627 | 0.1652 | — |
| VM | `w0` | 4.186 / 4.045 | 4.032 / 3.926 | 0.1341 | — |

On a new reader in the warm repeat, the first `w0` top-only call
took 16.740 ms on 0.13, 16.271 ms by default on 0.14 and
16.259 ms with the cached API. Repeated calls on that reader
took 0.1138 ms with the cached API. Choose it only for
[immutable snapshots](../impact.md#reusing-a-validated-summary)
where deferring the primary posting check is acceptable.

### Other queries and page sizes

These are **top-only ms**, 0.13 → 0.14 with default integrity checks.
Limit 20 unless shown. The rare OR combines `quasar`, `nebula` and
`pulsar`; the common OR combines `w0` through `w3`.

| Fixture and query | First host run | Warm repeat | VM |
| --- | ---: | ---: | ---: |
| 10M, clean, common OR | 43.785 → 41.553 | 41.817 → 39.476 | 40.518 → 42.209 |
| 10M, updated, common OR | 46.332 → 43.791 | 44.035 → 42.227 | 50.035 → 51.060 |
| 10M, updated, rare OR | 2.585 → 2.700 | 2.119 → 2.127 | 2.148 → 2.351 |
| 2M, updated, common OR | 9.307 → 8.892 | 8.604 → 8.381 | 8.431 → 8.662 |
| 100K, clean, `title:deploy` | 0.0359 → 0.0371 | 0.0359 → 0.0367 | 0.0351 → 0.0442 |
| 100K, updated, `title:deploy` | 0.0918 → 0.0962 | 0.0919 → 0.0960 | 0.0946 → 0.1008 |
| 10M, updated, `w0`, 33 hits | 58.159 → 21.063 | 57.870 → 20.501 | 54.554 → 21.719 |
| 10M, updated, `w0`, 100 hits | 58.410 → 21.268 | 57.887 → 20.491 | 54.587 → 21.719 |

Across the 60 ordinary medians (30 fixture/query combinations with
two collectors), 38 fell and 22 rose on the first run. On the repeat,
37 fell and 23 rose. In the VM, 19 fell and 41 rose. These counts give
equal weight to each median regardless of query cost. The two deeper
pages are separate. Across these three runs, 17 medians rose each time,
13 fell each time and 30 changed direction. We show the extra VM
runs [by file location](#same-vm-different-file-locations) separately.

The clearest repeatable cost was `title:deploy`. Counting matches on
updated tickets took 6–7% longer in each of these three series and
lost all 18 pairs. On clean tickets the top-only slowdown ranged from
2% on the warm host repeat to 26% in the VM. The updated 10M counted rare OR rose 10.7%
on the first host run, 1.3% on the repeat and 5.7% in the VM.
All eight common OR medians improved in both host runs and regressed
in the VM. The compiler, CPU scheduling and filesystem differed between
host and guest. These measurements cannot isolate the cause.

For the host, the full requests used six alternating pairs, with
101 warm calls on tickets, 11 at 2M and five at 10M. The VM used
the full requests plus the deeper pages on updated 10M, with 71 warm
calls on tickets and five elsewhere. All VM processes used one Blood
worker with no CPU pinning. We excluded one process per mode and then
rotated 0.13, default and cached for six rounds. Those measured
processes recorded 34,554 major faults. The Tallyho counts, ordered IDs and
scores agreed across both compilers and all three modes.

### Same VM, different file locations

We repeated all six fixture blocks with the indexes in the guest
home directory, then on the guest's RAM-backed root filesystem.
Both the home directory and the original workspace use virtiofs.
In a final run we copied the executables into guest RAM as well.
We checked the filesystem types and devices and compared executable
bytes. We verified each snapshot with SHA-256 before and after the
block. The warm-ups, worker count and rotation order stayed the same.

Faster and slower compare the **60 ordinary medians** for 0.14
against 0.13. The common OR column covers eight of those comparisons.
Resource totals exclude warm-ups and cover 108 processes per run.

| Location | Faster | Slower | Common OR slower | Major faults | Input blocks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Workspace, virtiofs | 19 | 41 | 8/8 | 34,554 | 0 |
| Guest home, virtiofs | 19 | 41 | 8/8 | 34,554 | 0 |
| Data in RAM | 15 | 45 | 8/8 | 6,978 | 0 |
| Data and binaries in RAM | 18 | 42 | 8/8 | 0 | 0 |

Here are **top-only ms**, default path, 0.13 → 0.14. The last two
columns distinguish moving just the data from also moving the binaries.

| Fixture and query | Workspace | Guest home | Data in RAM | Both in RAM |
| --- | ---: | ---: | ---: | ---: |
| 10M updated, `quasar` | 0.1634 → 0.1627 | 0.1759 → 0.1654 | 0.1661 → 0.1841 | 0.1655 → 0.1669 |
| 10M updated, `w0` | 4.0449 → 3.9263 | 3.8492 → 3.8042 | 3.6592 → 3.6211 | 3.6133 → 3.5970 |
| 10M updated, rare OR | 2.1482 → 2.3514 | 2.1460 → 2.1322 | 2.0847 → 2.1000 | 2.1177 → 2.1688 |
| 10M updated, common OR | 50.0354 → 51.0597 | 49.6989 → 49.9172 | 46.0964 → 46.4420 | 46.3522 → 46.4554 |
| 10M updated, `w0`, 33 hits | 54.5544 → 21.7192 | 54.5503 → 21.5541 | 54.1958 → 20.6045 | 54.1284 → 20.4069 |
| 10M updated, `w0`, 100 hits | 54.5870 → 21.7189 | 54.4535 → 21.5724 | 54.3374 → 20.6050 | 54.1806 → 20.5169 |
| 2M updated, common OR | 8.4307 → 8.6620 | 8.6057 → 8.7329 | 8.5011 → 8.7819 | 8.4036 → 8.6193 |
| Tickets clean, `title:deploy` | 0.0351 → 0.0442 | 0.0351 → 0.0449 | 0.0350 → 0.0439 | 0.0356 → 0.0439 |
| Tickets updated, `title:deploy` | 0.0946 → 0.1008 | 0.0949 → 0.0990 | 0.0946 → 0.1254 | 0.0939 → 0.1012 |

In each extra run all 672 page checks, including warm-ups, matched
the host counts, ordered IDs and score bits. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-014.json)
include the repeats under `guest_home`, `guest_rootfs` and `guest_ram`.
Their queries follow the order in `final_guest`.

With the data in RAM, counted `title:deploy` on updated tickets
rose from 108.8 to 139.1 µs. Three of the six 0.14 process medians
were above 165 µs and the other three were below 113 µs. Moving
the binaries as well gave 108.5 → 112.6 µs. We retained every sample.

With both data and binaries in RAM, major faults fell from 6,978
to zero. All eight common OR medians were still higher on 0.14.
These runs used shared CPUs and took place sequentially. They
cannot isolate the effect of scheduling or compiler version.

### The full workload against native Tantivy

For a direct comparison, we repeated the [0.13 workload](performance-013.md#native-tantivy)
with the final 0.14 build. On each fixture we ran all six orders of
0.13, 0.14 and native Tantivy 0.26.2. These are **counted / top-only ms**
after 100 small commits. Both Tallyho columns use ordinary checks
and double precision. This is a separate host run on CPU 1.

| Fixture | Query | 0.13 | 0.14 default | Tantivy |
| --- | --- | ---: | ---: | ---: |
| 10M | `quasar` | 0.1413 / 0.1352 | 0.1397 / 0.1325 | 0.3948 / 0.2675 |
| 10M | `w0` | 2.890 / 2.781 | 2.999 / 2.848 | 21.051 / 0.5266 |
| 10M | rare OR | 2.131 / 2.096 | 2.075 / 2.189 | 1.967 / 2.412 |
| 10M | common OR | 43.993 / 44.131 | 42.089 / 42.235 | 83.911 / 190.594 |
| 10M | `w0` (33 hits) | 57.686 / 57.686 | 20.559 / 20.504 | 20.846 / 0.6457 |
| 10M | `w0` (100 hits) | 57.688 / 57.769 | 20.380 / 20.438 | 21.131 / 1.200 |
| 2M | `quasar` | 0.0697 / 0.0682 | 0.0664 / 0.0648 | 0.1133 / 0.0961 |
| 2M | `w0` | 0.2911 / 0.2725 | 0.2882 / 0.2674 | 4.309 / 0.3042 |
| 2M | rare OR | 0.4912 / 0.4870 | 0.4778 / 0.4706 | 0.5429 / 0.6372 |
| 2M | common OR | 8.766 / 8.617 | 8.312 / 8.232 | 17.076 / 38.753 |
| 100K tickets | `title:deploy` | 0.0968 / 0.0918 | 0.1027 / 0.0958 | 0.0989 / 0.0820 |
| 100K tickets | `body:timeout` | 0.0933 / 0.0920 | 0.0932 / 0.0921 | 0.0943 / 0.0806 |
| 100K tickets | phrase | 1.049 / 1.047 | 1.049 / 1.048 | 1.122 / 1.108 |
| 100K tickets | two-term OR | 0.2364 / 0.2311 | 0.2344 / 0.2297 | 0.3340 / 0.3307 |
| 100K tickets | tags | 0.0320 / 0.0319 | 0.0315 / 0.0312 | 0.3389 / 0.3186 |
| 100K tickets | range | 0.0233 / 0.0232 | 0.0219 / 0.0219 | 0.2960 / 0.2663 |
| 100K tickets | filtered OR | 0.2200 / 0.2172 | 0.2213 / 0.2187 | 0.6811 / 0.6714 |

On updated 10M, asking for 33 or 100 `w0` rows exposed different
trade-offs. Tallyho cut its scanning time by about 65% relative to
0.13. Counting matches took about 20–21 ms in both engines, but for
just the page Tantivy needed only 0.65–1.20 ms. Tallyho's cached API
cannot avoid the scan at those limits on this fixture. For the common
OR, default Tallyho took 42 ms top-only versus 191 ms for Tantivy.

Over all 30 ordinary queries across clean and updated snapshots, 0.14
had lower medians than Tantivy on **26 counted** and **25 top-only**.
These counts give a rare term the same weight as a broad OR. Every
match count agreed. For each query, both Tallyho collectors reproduced
the earlier ordered IDs and score bits. The two engines can still rank
hits differently. In particular, Tantivy retrieves stored IDs outside
the timed section. See [the cutoff check](#why-the-top-pages-differed)
for the single terms and the [score audit](#complete-rankings) below.

To repeat, use the `read` requests for 10M, 2M and tickets in that
order, updated then clean. On updated 10M append copies of `w0` with
limits 33 and 100. Use 5, 11 and 101 warm calls respectively per
query and collector. For tickets use `native-tantivy multi-read`.
Use one thread, one fresh process per engine and counted first.
Before each block warm up once in reverse column order. Then run the
six permutations in lexicographic order by column. The 108 measured
processes recorded no major page faults and 0 input blocks.
See `native_wide` in the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-014.json) for all timings,
segment counts, overlap and page hashes.

## Complete rankings

The [ranking driver](../../tests/ranked.blood) checks membership masks
and pages against every score. The [native audit](../../tests/native-tantivy/src/ranking.rs)
joins by stored ID and sorts both rankings by score, then ascending ID.
All **230 canonical top-20 ID lists** agreed with Tantivy for each
version across the two orders, including 20 empty lists. This
comparison includes ties below the cutoff and uses a common tie-break
for the pages. A strict reversal requires opposite ordering with no tie
in either engine.

We enabled physical statistics, bucketed lengths and `tantivy_f32`
on eligible queries. The fuzzy prefix stays in double precision.
Totals include filters and repeated matches across clean, one replacement,
one deletion, 100 commits and compaction. Reverse means reversing the
clauses in **both** engines. Each mismatch is a Tallyho score unequal
to the widened native score. Arrows show 0.13 → 0.14.

| Corpus | Matches per order | Mismatches, forward | Mismatches, reverse | Reversals, forward | Reversals, reverse |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K tickets | 722,550 | 39,762 → 39,762 | 39,762 → 39,762 | 500,692 → 500,692 | 500,692 → 500,692 |
| 2M | 27,035,891 | 8,882 → 8,882 | 13,774 → 13,774 | 0 → 0 | 0 → 0 |
| 10M | 135,211,307 | 32,004,930 → 4,016 | 32,064,656 → 5,931 | 44,594 → 0 | 0 → 0 |

- **IDF rounding.** The new [`idf_log`](../../tallyho/scoring.blood)
  targets the Arm `logf` algorithm in single-precision mode. The former
  implementation rounded a double-precision logarithm. On 10M the
  forward reversals removed were 2,397 clean, 39,800 after replacement
  and 2,397 after deletion. The matched 0.13 reverse run already had
  zero, unlike the [earlier audit](performance-012.md#complete-rankings).
  Platform logarithms can differ.
- **Addition order.** Every remaining ordered mismatch in the table
  came from the four-term OR and was at most two `f32` steps. Tallyho
  adds in request order; Tantivy can move scorers as they finish.
  Zero reversals still permits different ties. On 10M, Tantivy alone
  tied 4,338 pairs forward and 1,221 in reverse against 0.14.
- **Compacted tickets.** All ticket differences came from this snapshot.
  Tantivy reported 5,468,034 body tokens for 99,800 rows. Repeating
  only the native audit with `token_totals` set to `{"body":5569941,"title":517259}`
  left the title total unchanged. Correcting the body total
  brought **39,762** more scores into agreement, from 105,378 to all
  145,140, with zero reversals in each order. The override is diagnostic.
- **Other settings.** On updated 10M, switching to live statistics
  gave 41,174,112 forward reversals. On updated tickets, keeping
  physical statistics but disabling length bucketing gave 1,371,239.
  The timing results above do not measure the cost of `tantivy_f32`.

Across the [72 historical controls](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/ranking-012.json), 0.14 reproduced
66 binary score digests over a suite of 552 query lists and 782,258,218
matches. Only clean, replaced and deleted 10M changed, in both `f32`
orders. All 30 matched 0.13 streams reproduced the historical digests.
These hashes cover Tallyho scores; native traversal can vary independently.

## Reproduce

1. For the final timings use Tallyho `0844e1943829b4dea767409246e84922ad55cbaa`
   and baseline `13a6a3186fe4f81411dcbeeca5042f897ab67de8`. **Use each
   revision's own `bench/` and `tests/ranked.blood`.** The older driver
   lacks `cached_impacts`. Use the [0.13 host recipe](performance-013.md#reproduce)
   only for the toolchain and flags: Blood 0.0.23, static release,
   generic CPU, `-O3`, LTO off. For the VM use the
   [pinned 0.0.24 recipe](validation-014.md#repeating-the-checks).
   Build the [Rust comparator](../../tests/native-tantivy/README.md)
   in release mode with `--locked` (Tantivy 0.26.2). The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-014.json)
   also identify the initial scoring change `2ed180a`, the collector
   `23036d2` and each executable by SHA-256. The early timing and
   diagnostic runs used development binaries.
2. Follow the [fixture recipe](performance-013.md#reproduce) for
   synthetic 100K tickets and 2M and 10M ordered documents. **Build
   the clean Tallyho indexes with the 0.13 benchmark** and copy them
   before mutations. Each of 100 commits replaces eight rows
   and deletes two, all distinct. Keep each mask and live-ID file with
   its snapshot. Generate [the read requests](performance-012.md#reproduce)
   for the wider comparison.
3. Pipe each request below to `bench-static --json INDEX`. For
   single terms (the first command), also run `native-tantivy read INDEX`.
   Only the cached Tallyho run adds `| .cached_impacts=true` to the
   jq filter. Rotate the modes in table order. Take the median of
   `p50_ns` per query and collector. Repeat the first-use command with
   `top_first=false` and retain `first_ns` only for `first_cold`.

   ```bash
   jq -cj '.queries |= .[:2] | .repeats=17' "$work/read"
   jq -cj '.queries=[.queries[1]] | .repeats=5 | .top_first=true' "$work/read"
   jq -cj '.queries=[.queries[1] | .limit=(32,33,100)] | .repeats=3' "$work/read"
   ```

4. To check the cutoffs, repeat the first request separately with
   `.queries |= .[:2] | .queries[].limit=10000 | .repeats=1` on both
   engines. For each collector, verify that the last hit falls below
   the 20th score. Retain all hits at or above the 20th score, group
   them by score within each engine and compare the groups in descending
   order, sorting IDs within each group. Check the original top-20
   pages against their own scores and all IDs above the cutoff.
5. Use the [full score example](../../tests/native-tantivy/README.md#check-every-matching-score)
   and the [0.12 scoring controls](performance-012.md#reproduce).
   For the reverse control apply `.queries[].clauses |= reverse` before
   passing the same request to both drivers. Sum `count - exact_f64`
   and `reversed` over queries. Keep token overrides separate.

From the repository root, recompute the four warm `w0` top-only
medians in milliseconds for the updated 10M index:

```sh
git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/parity-014.json |
jq '
  def ms: .top_k | sort | (.[3] + .[4]) / 2000000;
  .warm_repeat.samples["large.updated"].focus[1] |
  {baseline: (.baseline | ms), default: (.default | ms),
   cached: (.cached | ms), tantivy: (.tv | ms)}
'
```
