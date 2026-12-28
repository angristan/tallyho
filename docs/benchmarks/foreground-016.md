# Reader freshness under writes

Queue a refresh if readers need to see progress during a burst of
writes and can wait between groups of requests. On the [final
reader](#repeat-on-the-final-reader), queuing cut median p95 lag from
**60.5 generations to 3**. Median p95 age fell from **271 to 13 ms**.
Read throughput fell in **67 of 72 pairs**. Polling lets a request
skip a busy lease, but readers can miss the whole burst.

The first comparison used the 0.16 engine at `4b5a00d` with the
contention driver from `d57ba4c`. The repeat used `cc5cedf` for both.
We also kept the earlier `9725ffe` maintenance runs (`frozen`) and
the 0.15 foreground reference (`dda0bc0`) separate.

## Reader freshness

Two writers split 100 batches by parity. Each batch replaced eight
documents and deleted two. One, two or four readers rotated through
counted queries and fetched the first hit when present. **Poll** tries
`try_reload_if_changed` before each search. **Queue** uses
[`with_reload`](../indexing/live-readers.md#serve-the-old-view-while-preparing-a-reload)
to wait for a shared lease on a worker while serving the pinned view.
The reader joins and installs the result between groups of requests.
Neither policy guarantees fairness or a freshness deadline.

At request start, lag counts generations behind the highest commit
that returned strictly earlier, floored at zero. Age starts at the
first such return newer than the served view, or is zero when current.
A commit can become visible before it returns, so these are lower
bounds on publication lag.

Each row gives medians of 24 trials. Within each trial, lag, age and
read time use reads intersecting a commit. Read time includes any
poll, search and lookup. Cycle time covers all reads and includes
dispatch, joins and installation through reader stop. The rate window
starts with the first commit and ends at the last return. Divide the
100 commits by that duration for commits/s. For reads/s count reads
finishing in the window, excluding the last return itself. Percentiles
use nearest ranks. Times are **ms**.

| Fixture | Policy | Lag p95 | Age p95 | Read p99 | Cycle p99 | Reads/s | Commits/s | Reloads | Catch-up |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100K tickets | Poll | 14.5 | 80.29 | 2.29 | 2.29 | 5,451 | 180.9 | 25 | 2.00 |
| | Queue | 3 | 13.97 | 2.47 | 2.54 | 4,920 | 183.1 | 79.5 | 3.44 |
| 2M ordered | Poll | 58.5 | 303.05 | 10.99 | 10.99 | 924 | 181.3 | 5 | 5.38 |
| | Queue | 3 | 17.49 | 11.40 | 11.40 | 813 | 168.5 | 68 | 3.62 |
| 10M large | Poll | 89 | 406.18 | 49.34 | 49.34 | 218 | 179.4 | 1 | 18.02 |
| | Queue | 6.5 | 43.03 | 58.43 | 59.97 | 177 | 186.9 | 38.5 | 15.56 |

Reloads sum across readers before the last return. Every reload here
advanced the generation, though a reopen can keep the same generation.
The longest polling streak was **781 consecutive `.Busy` results**.
In eight polling trials no reader advanced before the last return.
All readers converged. Catch-up measures from the last return to the
last reader's final check. The worst cases were 54.07 ms polling and
69.51 ms queued.

Queuing reduced p95 lag in every pair and p95 age in 71. The median
within-pair changes were −39 generations and −224.72 ms. It lowered
cycle p99 in only 35 pairs and reduced commit throughput in 51.
Across the 72 pairs the median changes were −61 reads/s, −9.5
commits/s and +66.6 ms of whole-process CPU time. The largest
individual lags were 99 generations polling and 23 queued. In round
zero of `tickets.2.6.0`, p95 lag fell from 19 to 15 while p95 age
**rose from 111.25 to 192.63 ms**. The queued run completed 111
commits/s against 143 polling.

That pair also had the slowest commit in each mode. Of 161.18 ms
polling and 236.91 ms queued, acquiring the exclusive lease took
152.53 and 228.38 ms respectively. File and directory syncs together
took 8.12 and 7.61 ms in those calls. One writer can be waiting while
the other syncs. Adding both writers' timers double-counts elapsed
time where they overlap.

The [paired trials](contention-016.json) cover 14,400 commits and
188,745 reads, of which 188,722 overlapped a commit. Exclude both
sides if either is missing, has no overlap or truncates a reader at
8,192 samples with writes pending. All 72 pairs qualified. No interval
log clipped. We checked generations and match counts in publication
order. The report omits hit IDs, so these checks cannot establish
ranking parity. The earlier polling-only `diagnosis` runs are separate.

## Repeat on the final reader

We repeated the same schedule after bounding temporary storage and
adding cancellation between directory decodes. All 72 pairs qualified:
14,400 commits, 336 readers, 186,874 reads, 186,860 overlapping a
commit. No interval log clipped. The [repeat](contention-replay-016.json)
ran separately on a shared host. Compare policies within each pair;
the difference between runs cannot isolate the effect of those changes.

| Fixture | Lag p95, poll → queue | Age p95 (ms) | Cycle p99 (ms) | Reads/s | Commits/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100K tickets | 33 → 2 | 121.31 → 4.93 | 1.47 → 1.56 | 7,873 → 7,012 | 266.5 → 249.1 |
| 2M | 61.5 → 3 | 273.91 → 11.94 | 8.47 → 8.74 | 1,187 → 885 | 196.4 → 189.9 |
| 10M | 91.5 → 7 | 486.24 → 54.11 | 65.59 → 63.80 | 221 → 177 | 190.0 → 178.3 |

Queuing lowered both p95 lag and age in every pair. The median paired
changes were −56 generations and −250.10 ms. Polling went as long as
1,178 checks in a row without acquiring a lease. No reader advanced
before the last return in 14 polling trials. Queued readers advanced
in every trial, though an individual request still lagged by as many
as 40 generations. All readers converged; the worst catch-up times
were 146.68 ms polling and 65.74 ms queued.

Cycle p99 fell in only 19 pairs. Even on 10M, where the table shows
a lower median p99, it rose in 17 of 24 pairs. The median paired
change there was **+2.86 ms**. In 22 of the 48 trials on 10M, there
were fewer than 100 reads, so cycle p99 equaled the maximum.

Queuing reduced commit throughput in 55 of 72 pairs. Across all
pairs the median changes were −129 reads/s,
−13.7 commits/s and +82.3 ms of process CPU time. The slowest commit
spent 128.11 of 131.86 ms acquiring the writer lease.

## During a sync

The [foreground driver](../../tests/foreground.blood) asks a different
question: how much work can a pinned reader finish before a scoped
commit returns? On 10M documents, each round tries an observer reload,
runs one of four counted queries on the old view and fetches `d00000000`.
A round counts as pending if the poll after the lookup still sees the
write unfinished. Gaps run between lookup completions, including step
start and join as endpoints. They include validation and waits of up
to 1 ms between rounds.

Each cell shows **pending rounds / longest gap in ms**. Real runs
used 100 commits. Each delayed run added 4,534,751 µs before one real
sync on the first commit. Both [host series](foreground-016.json)
used four workers.

| Series | Version | API | Real | File delay | Directory delay |
| --- | --- | --- | ---: | ---: | ---: |
| First | 0.15 | Direct | 62 / 72.1 | 179 / 566.2 | 239 / 85.5 |
| | 0.15 | Buffered | 67 / 79.7 | 231 / 128.0 | 219 / 154.9 |
| | 0.16 | Direct | 88 / 716.7 | 151 / 1,144.0 | 283 / 80.7 |
| | 0.16 | Buffered | 81 / 701.7 | 243 / 74.1 | 191 / 276.8 |
| Repeat | 0.15 | Direct | 60 / 89.4 | 315 / 89.4 | 347 / 48.4 |
| | 0.15 | Buffered | 69 / 75.6 | 327 / 54.3 | 307 / 171.1 |
| | 0.16 | Direct | 69 / 65.6 | 328 / 52.2 | 331 / 53.6 |
| | 0.16 | Buffered | 61 / 57.3 | 299 / 68.9 | 319 / 96.3 |

On the loaded host, the first 0.16 direct file-delay run spent
**1,143.47 ms** searching for `quasar` in its first round. The
observer reported `.Unchanged` in 0.42 ms. The same run on repeat
had a 52.17 ms maximum gap. Both series ran under load; the clocks
include descheduling and cannot isolate the cause. Every observed
completion followed the last sync. The caller still has to join and
check the result. Foreground progress gives no latency bound.

## Maintenance and full compaction

The [update driver](../../tests/updates.blood) timed each synchronous
commit separately from the next reload. Buffered runs kept a writer
open and charged staging to the commit. Each API ran once per fixture
on `4b5a00d`. Times are **ms**. Sync share is total file and directory
sync time divided by total commit time.

| Fixture | API | Commit p50 | p99 | Max | Reload p99 | Sync share | Bytes written |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 100K | Direct | 4.50 | 16.68 | 18.59 | 3.02 | 82.1% | 1,124,502 |
| | Buffered | 7.25 | 26.49 | 30.97 | 2.11 | 88.6% | 1,124,502 |
| 2M | Direct | 7.41 | 26.55 | 88.91 | 1.02 | 90.8% | 557,771 |
| | Buffered | 3.71 | 7.18 | 8.80 | 0.87 | 85.5% | 557,771 |
| 10M | Direct | 3.98 | 7.03 | 7.45 | 1.41 | 84.8% | 621,330 |
| | Buffered | 7.86 | 18.14 | 18.89 | 3.64 | 89.9% | 621,330 |

Both APIs issued 104 file and 104 directory syncs per replay, with
an extra pair at commits 25, 49, 73 and 97. Application bytes exclude
filesystem overhead. The 88.91 ms direct commit spent 81.95 ms in
file sync. These single runs give no consistent speed advantage to
buffering. Both builds and both APIs matched the reference pages
(totals, IDs and scores) at open and after every commit, and produced
the same final `CURRENT` per fixture.

After the direct replay we ran maintenance, then full compaction.
Maintenance times include process startup, validation and output.
The compact timer covers only the call; reload follows separately.

| Fixture | Segments after writes → maintenance → compact | Maintenance (ms) | Compact (s) | Reload (ms) | Compact bytes written |
| --- | --- | ---: | ---: | ---: | ---: |
| 100K | 110 → 11 → 4 | 103.67 | 1.84 | 7.54 | 20,651,455 |
| 2M | 140 → 41 → 23 | 32.79 | 7.84 | 58.31 | 254,797,128 |
| 10M | 300 → 201 → 115 | 27.88 | 53.48 | 655.85 | 1,264,934,308 |

Both operations preserved the live count. The 0.15 CLI verified the
maintained snapshots and the 0.16 CLI verified the compacted ones.
A second garbage collection after compaction removed nothing.

## Reproduce

Use the [fixture recipe](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-013.md#reproduce) and check the
starting `CURRENT`, mixed requests and query order against the
[per-run data](maintenance-016.json). Start each trial on a fresh
copy. The contention and foreground runs used CPUs 0–7 and Blood
0.0.23.

- Follow the [contention instructions](methods/contention.md#run-on-a-disposable-index).
  Run four rounds, alternating policy order. Use readers/workers
  `1/4`, `1/8`, `2/8` and `4/10` with `--parallel`, and `2/6` and
  `4/10` without. Compare `direct` and `queued` within each round
  in `series` in [contention-016.json](contention-016.json) and
  [contention-replay-016.json](contention-replay-016.json).
- Use the [foreground and updates commands](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/foreground-015.md#reproduce)
  with `mixed` even for the delayed first batch. Repeat both APIs
  and both delay positions. See `fgready` and `fgrepeat` in
  [foreground-016.json](foreground-016.json).
- Run `updates-static` with `--io` on all three fixtures, with and
  without `--writer`. Keep the direct copy for maintenance and full
  compaction. In [maintenance-016.json](maintenance-016.json) look
  under `runs` for keys such as `corrected.large.direct`. The legend
  gives the column order for each of the 100 steps.

For example, set `index` to the disposable copy after the direct run,
`old` and `new` to the 0.15 and 0.16 CLIs and `updates` to the 0.16
update driver. Use `mixed` from the same fixture.

```bash
set -euo pipefail
"$new" maintain "$index"
"$old" verify "$index"
"$new" gc "$index"
jq -cj '{queries,batches:[],compact:true}' mixed |
  "$updates" "$index" --io > compacted.json
"$new" verify "$index"
"$new" gc "$index"
"$new" gc "$index" | jq -e '.synced and (.removed == []) and (.failed == []) and (.skipped == [])'
```

Check `documents`, `generation` and `segments` after each operation.
Full compaction advances the generation once per output segment.
The final generations here were 115, 164 and 416 respectively.
