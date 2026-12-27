# Serving reads during durable writes

On a ten-million-document index, the longest synchronous commit took
**4.883 seconds**, including 4.867 seconds in file sync. An application
that waits for this call before serving the next request can still stop
responding for seconds.

With [scoped commits](../writer.md#read-while-a-commit-runs), a caller
can keep serving a pinned reader on the foreground thread. With a
4.535-second delay added to one sync, the [final host runs](#mixed-queries-on-the-final-engine)
completed **263–275 rounds** of a search and a stored lookup while
the commit was still pending. The four queries included a broad OR.
The [offline replay](#offline-replay) completed **331–351 rounds**
under the same delay. A real 3.434-second interval in an earlier build
allowed 109 rounds, including broad queries. The caller still joins
the commit and must check its result before reporting success.

[Measurements, inputs and per-step timings](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/foreground-015.json) ·
[Reader behavior](../live-readers.md#skip-a-contended-reload) ·
[Validation](validation-015.md)

## What can still stall?

`with_commit` and `with_writer_commit` start one write in a task scope.
While it runs, the callback can serve the old index and use
`try_reload_if_changed` on another reader. If an exclusive writer
holds the lease, the refresh returns `.Busy`. The old snapshot remains
valid. Other lock errors propagate. Opening a file, reading metadata or
faulting in mapped pages can still wait on storage.

Run the callback on a pool with capacity to overlap the work. A serial
scheduler or an exhausted pool can run the write inline. Returning from
the callback early still waits for the join. `commit_finished` reports
completion, including errors and conflicts. A timeout leaves the write
running. The [publication protocol](../transactions.md) still checks
the writer's base, guards the manifest, serializes writers and syncs each
temporary file before renaming it and syncing its directory. If directory
sync fails after publication, handle `.Uncertain` by reconciling the
visible generation and checkpoint before retrying.

## Blocking calls

Each series starts with 200 segments on Btrfs. A fresh copy receives
100 small commits, each replacing eight documents and deleting two.
The host measurements use the builds listed in the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/foreground-015.json).
There, `revisions.final` refers to `f358a30`, used for the paired
blocking comparison and the first foreground measurements. `after_crc`
covers a second foreground comparison on `e70b5b5`, after the
[search checksum fix](parity-015.md#deep-pages). The commit mechanism
and both measurement drivers stayed the same.
The [update driver](../../tests/updates.blood) times each write, reloads
and runs a rare term, a common term, a sparse OR and a common OR, with
and without a total. A buffered run includes staging in the write timer
and keeps its writer open. `--io` also times file and directory syncs
inside each write. Timings are nearest ranks in milliseconds.

| Series | API | Commits | p50 | p99 | Maximum | Over 1 s | Time in syncs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.14 diagnosis | Direct | 400 | 6.342 | 1,225.298 | 1,796.338 | 6 | 94.7% |
| 0.14 diagnosis | Buffered | 400 | 6.471 | 49.839 | 385.522 | 0 | 95.4% |
| 0.14 paired | Direct | 200 | 7.551 | 19.939 | 147.922 | 0 | 90.4% |
| 0.15 paired | Direct | 200 | 7.652 | 799.495 | 1,267.661 | 2 | 97.4% |
| 0.14 paired | Buffered | 200 | 7.214 | 783.428 | 1,636.269 | 2 | 97.6% |
| 0.15 paired | Buffered | 200 | 6.532 | 432.573 | 4,882.903 | 1 | 98.3% |

The two paired rounds reversed the order of both APIs and versions.
The longer 0.15 tails in this sample matter for synchronous callers.
Slow syncs varied even between runs of the same executable. For example,
the two buffered 0.15 runs had maxima of 12.865 and 4,882.903 ms.
Step 64 of the latter spent 4,866.731 ms in file sync and 15.409 ms in
directory sync. The measurements do not establish a change in the
probability of a slow sync. A separate 0.14 diagnostic replacing the four
queries with one absent term saw no write over 24 ms across 1,200 commits.

Every complete `--io` replay wrote 621,330 application bytes. Four
commits (25, 49, 73 and 97) wrote immutable packs before publishing
`CURRENT`. The resulting manifest and four pack hashes matched the
[earlier fixture](performance-013.md#write-latency). Application bytes
exclude filesystem metadata, write amplification and unrelated I/O.

## Foreground rounds

The [foreground driver](../../tests/foreground.blood) pins two readers.
Before each step it records the expected pages and stored document.
It launches the write and repeats these operations in the callback:

1. Try to refresh the second reader. Record `.Busy`, `.Unchanged` or
   `.Reloaded`.
2. Run one counted query and fetch `d00000000` on the pinned old reader.
3. Poll completion, compare the generation, total, IDs, score bits and
   document against the old view, then wait up to 1 ms for completion.

A **pending round** finishes the lookup and sees the write unfinished.
Round duration covers the refresh, search and lookup. A **gap** runs
between successive lookup completions, including step start and join
as endpoints. It includes validation, waits and scheduling. In the
data, `time_to_first_lookup_ms` is the first such gap, including any
buffering and scheduling before the first refresh attempt. A last
lookup can outlast the write. **Join** includes staging, scheduling
and any foreground overrun. It is a different measurement from the
blocking write timer above.

After the join the driver checks the old view again, refreshes both
readers and requires the expected generation. All 100-commit replays
reached generation 300 with matching manifest and packs. No step reached the
8,192-round cap. Every observed completion followed the final sync.

The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/foreground-015.json) include all 36,524 pending round
durations from 32 host runs in `pending_round_ns`. Each array uses
observation order. Split it by the `pending` count in each `step`
row to recover individual commits. For example, from the repository
root, recompute the final host p99s in ms:

```sh
git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/foreground-015.json |
jq '.pending_round_ns.after_crc | map_values(
  sort | .[((length * 0.99 | ceil) - 1)] / 1000000
)'
```

### Real syncs

Two untraced rounds of `f358a30` ran the four queries in rotation
on the same schedule. Each row covers 100 commits. The second round
started with the buffered writer. Every time column is in **ms**.

| Round | API | Reads | Pending | Busy | Max busy check | Max pending round | Max gap | Max join |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | Direct | 159 | 69 | 83 | 0.610 | 60.732 | 87.058 | 150.321 |
| A | Buffered | 155 | 69 | 74 | 0.476 | 9.771 | 76.179 | 81.958 |
| B | Direct | 160 | 78 | 87 | 0.479 | 66.358 | 87.925 | 104.287 |
| B | Buffered | 167 | 76 | 100 | 0.462 | 10.078 | 88.832 | 94.235 |

A busy check can precede a search that outlasts the write. Pending and
busy counts can therefore differ. Neither untraced round hit
a multi-second sync. The intermediate build `f08ec1e` did:

- A direct write joined after 2,957.920 ms. The callback completed
  145 rounds, 144 while still pending. Its longest gap was 72.318 ms.
- The longest buffered step joined after 3,433.881 ms. File sync took
  1,797.190 ms and directory sync 1,568.559 ms. Of 110 reads, 109 were
  pending. The longest pending round took 110.934 ms and the longest
  gap 112.246 ms.
- A different buffered step had a **492.363 ms gap**. The busy check
  took 0.029 ms, the common OR took 491.252 ms and the write had
  finished by the next poll. No foreground latency bound follows from
  avoiding the lease wait.

A separate traced run verified both APIs. Each issued exactly
104 file `fsync` calls, 104 `renameat` calls, 104 directory `fsync`
calls and zero `fdatasync` calls. We checked the order and paths for
every replacement, including the packs. The direct and buffered runs
recorded 96 and 101 contended nonblocking lease attempts respectively.
Tracing adds overhead; these timings stay separate in the data.

### Delayed file and directory syncs

For a repeatable long wait we added 4,534,751 µs before one real sync,
matching the [0.13 file-sync observation](performance-013.md#write-latency).
Each row starts from a fresh snapshot and uses only the first commit,
a miss on `absenttallyhoprobe` and the stored lookup. These are artificial
delays on `f358a30`. Times are **ms**.

| Delay | API | Pending reads | Pending p99 | Max pending | Max gap | Join |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| File | Direct | 3,244 | 0.311 | 1.450 | 4.803 | 4,543.176 |
| File | Buffered | 3,251 | 0.316 | 3.042 | 7.556 | 4,543.112 |
| Directory | Direct | 2,848 | 0.489 | 92.822 | 167.674 | 4,672.024 |
| Directory | Buffered | 3,543 | 0.258 | 2.176 | 4.813 | 4,542.288 |

The 167.674 ms gap includes a 166.554 ms search. From step start,
the final sync ended at 4,548.747 ms and the search at 4,671.991 ms.
The next poll, after the lookup, observed completion. See
`largest_gap_timeline_ns` in the direct directory-delay record.
In an intermediate buffered file-delay run, a pending round
took **236.528 ms** and the gap reached 237.858 ms. The search accounted
for 236.429 ms. These timings include descheduling. The data also give
the control with one second added at each barrier.

### Mixed queries on the final engine

We repeated the host measurements on `e70b5b5`, rotating through
the rare term, common term, sparse OR and common OR for both the
100-commit replay and the artificial delays. With no added delay,
the direct and buffered runs completed 46 and 43 pending rounds.
The longest joins took 80.346 and 228.964 ms. In the latter, the
first search took 228.386 ms and the write finished before the
next poll.

With the same 4,534,751 µs delay on the first commit, each query
completed at least 65 times while the write was pending. Times
are **ms**.

| Delay | API | Pending reads | Busy | Pending p99 | Max pending | Max gap | Join |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| File | Direct | 271 | 271 | 60.313 | 107.187 | 108.293 | 4,574.507 |
| File | Buffered | 275 | 275 | 59.701 | 60.077 | 61.141 | 4,566.279 |
| Directory | Direct | 263 | 262 | 71.953 | 177.446 | 178.508 | 4,580.691 |
| Directory | Buffered | 267 | 267 | 67.156 | 81.247 | 82.311 | 4,594.366 |

The longest pending round spent 177.405 ms in the common OR and
0.024 ms checking the lease. A caller that needs shorter gaps must
also bound the work it does in each round.

## Offline replay

We repeated the 10M schedule with `f358a30` in an offline Linux VM,
using Blood 0.0.25, four workers and a fresh copy on `tmpfs` for
each case. The direct and buffered versions of both drivers reached
the same final `CURRENT` and pack hashes as on the host. Each ran
104 file syncs and 104 directory syncs. The blocking drivers counted
621,330 application bytes each. The 100-commit foreground runs used
the miss query. Neither encountered a busy lease.

We then delayed one sync by 4,534,751 µs on just the first commit
and rotated through all four queries. Every query completed at
least 82 times while the write was pending. Each join followed
the final sync. Times are **ms**.

| Delay | API | Pending reads | Busy | Max pending round | Join |
| --- | --- | ---: | ---: | ---: | ---: |
| File | Direct | 340 | 339 | 65.174 | 4,536.236 |
| File | Buffered | 346 | 346 | 54.632 | 4,536.769 |
| Directory | Direct | 351 | 351 | 47.199 | 4,576.178 |
| Directory | Buffered | 331 | 331 | 62.742 | 4,560.371 |

This checks foreground progress, publication order and the resulting
files with the pinned compiler. A memory-backed filesystem cannot
test persistence across power loss or predict disk latency.

## Reproduce

Use the [10M fixture recipe](performance-013.md#reproduce) with the
0.14 benchmark to build the clean snapshot. Keep the `mixed` and
`cheap` requests and point `clean` to the clean index. Check hashes
against the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/foreground-015.json). On Linux, set `scratch` to
the absolute path of a private directory on the same reflink-capable
filesystem as `clean`. Run the following in Bash with room for copies.
The example uses the current toolchain. The measured builds used
[Blood 0.0.23 on the host](validation-015.md#which-code-ran).

```bash
set -euo pipefail
out=$(nix-build --no-out-link bench.nix --argstr driver foreground)
updates=$(nix-build --no-out-link bench.nix --argstr driver updates)
export BLOOD_THREADS=4
trial() (
  tmp=$(mktemp -d "$scratch/trial.XXXXXXXX")
  trap 'rm -rf -- "$tmp"' EXIT
  cp -a --reflink=always "$clean" "$tmp/index"
  cmd=$1; shift
  "$cmd" "$tmp/index" "$@"
)
trial "$updates/bin/updates-static" --io < mixed > writes.json
trial "$out/bin/foreground-static" d00000000 0 0 < mixed > rounds.jsonl
jq -cj '.batches |= .[:1]' cheap |
  trial "$out/bin/foreground-static" d00000000 4534751 0 --writer > delay.jsonl
```

Repeat on fresh copies with and without `--writer` and with the delays
swapped. For the final host comparison, replace `cheap` with `mixed`
in the `jq` command. For the offline replay, copy the clean index to `tmpfs`
without reflinks, use `cheap` for both full runs and truncate `mixed`
to the first batch for the delayed runs.
For the trace use `strace -f -qq -ttt -T -y` and select
`fsync,fdatasync,flock,rename,renameat,renameat2` on the driver.
The host ran blocking measurements on CPU 5 and foreground measurements
on CPUs 4–7. The host was shared and the page cache was left in place.
