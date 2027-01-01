# Stress publication and recovery with `th`

Run this opt-in check against a native release build on Linux. It uses
synthetic shipments in a new private temporary directory. The only required
argument is the executable. It never accepts an existing index.

```sh
app=$(nix-build --no-out-link default.nix)
python=$(nix-build --no-out-link -E '(import ./pkgs.nix).python3')
"$python/bin/python3" -ISB tests/stress.py "$app/bin/th" --rounds 2
```

For a sustained run with an existing build:

```sh
python3 -ISB tests/stress.py ./th --rounds 500
python3 -ISB tests/stress.py ./th --rounds 1000 --seed 1601
```

Use Python 3.14 with assertions enabled. The harness uses the standard
library and runs separately from the Nix build and regular integration
checks. Set `TMPDIR` to exercise a particular local filesystem with
advisory locks, atomic rename, directory sync and Unix unlink semantics.
The crash tests require permission to trace a child that requests tracing
at launch. A blocked trace or missed crash point fails the run.

The 1,000-round run with seed 1601 on Linux x86-64 completed 24,000
batches from three writers, 16,000 concurrent reads and 1,001
compactions. At generation 25,002, `verify` and the independent replay
agreed on all 523 live shipments. The same seed can produce a different
live count if writers finish in a different order. For embedded query
throughput and reader freshness use the [contention driver](../benchmarks/methods/contention.md).

## Concurrent publication

The default is 10 rounds on the same index. Each round starts six native
processes behind an exclusive `LOCK` lease held by the harness. Once all
have launched, the harness releases the lease. Three independent writers
each submit eight checkpointed batches. Two readers each open eight
snapshots, and a compactor rewrites the index. Each worker starts its
next command as soon as its previous one finishes. The OS chooses the
interleaving. The 500-round example runs 12,000 batches, 8,000 concurrent
reader commands and 501 compactions including the final rewrite. It
should end at generation 12,502: one seed, 25 publications per round
and one final compaction.

The seed contains 768 shipments. With `--seed`, all three writers draw
from the same 1,024 parcel IDs. A batch replaces or deletes 1–64 distinct
parcels and replaces the hub. An ID can be deleted while absent or
reinserted after a deletion. With the same Python version the seed fixes
each writer's requests. The operating system still chooses publication
order, so the final document count can vary from run to run.

Without `--seed`, writers replace rotating groups of 24,
update the same hub, add a scan and delete the previous scan. This keeps
the live set bounded at 1,060 documents. All batches and rewrites fit
in one segment. The harness requires contiguous generations and replays
the receipts in generation order. It also checks real-time ordering: an
operation must see at least the generation of any operation that finished
before it started, and a new publication must advance it.

- `search-highlighted` returns the full shipment text from each hit's
  stored record. IDs, counts and revisions must match the replay at the
  page's own generation.
- `search-after` pages through delayed shipments. All pages must agree
  on generation and total, with every expected ID present exactly once.
- After each round the harness reopens the index, checks `verify`, both
  searches and the last writer's checkpoint. The final compaction must
  leave one segment and no staging directories.

## Interrupted publication and damage

Before launching any threads, the harness runs a separate child for each
crash. Linux `ptrace` stops that child at syscall boundaries. The parent
checks the filesystem while the child is stopped and sends `SIGKILL` at
the first matching boundary. No sleep interval selects the outcome.

The [staging checks](../indexing/maintenance.md#collect-abandoned-staging-files)
stop builds during directory creation, marker initialization, file
registration and each part of a large segment write. A second process
runs `gc-staging` while the writer holds its lock, then again after the
kill. It must leave the live build alone, preserve unmarked or incomplete
claims, and recover the verified writes. A truncated directory models
a short write. The interrupted first split commit also exercises recovery
and retry before `CURRENT` exists. Two more stops interrupt the
collector itself, before and after it removes `OWNER`. A fresh compaction
must preserve the document and checkpoint in every case. A separate
test kills four maintenance attempts at the same generation. It runs
collection with a fifth attempt paused, checking that the live slot,
hard-linked files and unexpected non-UTF-8 names survive.

| Observed boundary on a generation 2 index | Expected result after reopening |
| --- | --- |
| First split segment in `.txn-0` | Generation 2; GC leaves the staged file alone |
| First segment installed, second still staged | Generation 2; GC removes only segment 3 |
| Both segments published by replacing `CURRENT` | Generation 4, including the delete and new checkpoint |
| Compaction retries after a competing commit, then replaces `CURRENT` before retiring inputs | Generation 4, including the competitor's changes; GC removes segments 1, 2 and 3 |
| Direct commit installs its segment before replacing `CURRENT` | Generation 2; GC removes segment 3 |

The split batch exceeds the [16 MiB chunk target](../indexing/transactions.md)
with 68 synthetic scan histories. During compaction the harness pauses
the child after staging segment 3, commits a replacement and an insertion
as generation 3, then resumes the compactor. It must rebuild from the
winning generation. Each case checks the recovered contents,
checkpoint and [collection report](../indexing/maintenance.md#collect-unreferenced-segments).
It checks that `gc` leaves staged files in place and that `gc-staging`
can then reclaim the abandoned directory. Finally it commits another batch
and verifies the reopened index again.

Two stops exercise compaction of an [ordered base](../storage/flat.md) with 4,096
rows. A second commit replaces the first row, deletes the last and adds
a new ID. The harness kills the compactor after installing segment 3
and kills its retry just after replacing `CURRENT`. GC must remove
segment 3 on the first attempt and segments 1 and 2 on the retry.
Both snapshots must return the same live rows and checkpoint. Flipping
a bit in the replacement record must leave the postings and another
record readable while `get` on that ID, `verify`, `gc` and `compact`
fail. Restoring the original bytes must allow another rewrite.

Five more stops exercise [small commits](../indexing/transactions.md#small-commits).
An inline publication after generation 9 must reopen at generation 10
with a compressed run.
For rollover, an empty generation 10 separates two small writes. Killing
the writer after it installs `seg-9.th` but before the manifest rename
must preserve generation 10 and its checkpoint. GC removes the orphan
pack and a retry publishes generation 11. Killing the writer after the
rename must expose generation 11 and keep the referenced pack. The
last two stops repeat those checks at generations 32 and 33. A full
run of 24 compressed frames triggers this rollover without a gap.
After publication the harness flips a bit in the last packed frame,
truncates the pack digest and cuts into the inline frame in `CURRENT`,
restoring and verifying the snapshot between cases. Each fault must
block `verify`, `gc` and even a lookup in a standalone segment.

A separate fixture retains an unpublished segment while one bit at a time
is flipped in the manifest checksum, segment directory, postings, stored
records and term transducer. Both `verify` and `gc` must report corruption
without changing the damaged files or removing the orphan. The harness
restores the original bytes and rechecks the index between cases.

A nonzero exit indicates failure. Each command and launch barrier has
a 60-second timeout. The harness removes its temporary indexes on normal
exit and on assertion failures. These checks cover process death with
the kernel still running. They cannot establish power-loss durability,
storage hardware behavior or coverage of every possible interleaving.

## Automatic merges when Linux denies worker creation

Run this separate probe as an unprivileged user on Linux with glibc.
From the checkout root, use Blood 0.0.30 with the locked `regex` package
already cached and a temporary filesystem that allows execution:

```sh
(
  set -eu
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  cp -R workspace.blood package.lock tallyho cli "$tmp/"
  mkdir "$tmp/bench"
  cp bench/package.blood "$tmp/bench/"
  cp tests/auto_merges.blood "$tmp/bench/main.blood"
  (cd "$tmp" && blood --frozen build --release measure.main -o ./probe)
  python3 -ISB tests/auto_merges.py "$tmp/probe"
)
```

The launcher gives only the probe child `BLOOD_THREADS=4` and
`RLIMIT_NPROC=1`. It runs the probe in a fresh private directory and
kills it after 30 seconds if it hangs. A control fork must run on the
caller's thread before the caller joins it. This checks the inline path
even when the pool's reported width varies.

An empty `with_auto_merges` callback must run without creating an index
or scheduling maintenance. On a separate path, eight synthetic commits
must drain in one successful maintenance attempt. Reopening must show
eight documents in one segment at generation 9 with checkpoint `offset:7`.
