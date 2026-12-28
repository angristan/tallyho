# Stored records and reader refresh

Use `bench-th --store` to compare storage formats with identical synthetic
input. Build each revision in the [project build environment](../../../default.nix)
with `blood build --release --opt 3 measure.main -o bench-th`. Record the
compiler version, machine, CPU limits and filesystem. Keep one copy of each
JSON input and give each writer a fresh index path.

From the workspace root, in a disposable directory containing the release
binary and `tests/tantivy.py`:

```sh
python3 -ISB -c 'from pathlib import Path; import runpy; corpus=runpy.run_path("tests/tantivy.py")["corpus"]; corpus(Path("short.json"),300,24); corpus(Path("long.json"),300,1024)'
for p in short long; do
  ./bench-th --store write "$p" 100 < "$p.json"
  ./bench-th --store sequential "$p" 300 3
  ./bench-th --store random "$p" 500 3 173
  ./bench-th --store verify "$p" 2
  ./bench-th --store compact "$p"
  ./bench-th --store random "$p" 500 3 173
done
```

This smoke test builds three commits per profile. For larger runs, change
the generator sizes and set the sequential count to the document count for
a full pass. The [generator](search.md) uses the same IDs for both
profiles: `d00000000`, `d00000001`, … in input order. Each document must
have one `body` text field and no other data. Use a single JSON batch with
no deletes, up to 256 MiB and 1,000,000 documents. Engine limits still
apply. Use dedicated synthetic indexes with no concurrent writers.

## Timing boundaries

Each invocation prints one JSON object. `elapsed_ns` is total elapsed time
inside the stated boundaries. Divide by `repeats` for time per pass, and
again by `count` for average time per get. For write, verify and compact,
`count` is the number of documents. `segments` describes the snapshot
after the operation.

- `write ROOT BATCH_SIZE` requires a nonexistent path. It sums the times
  of `tallyho.commit` calls, including publication. Reading stdin, decoding
  JSON, checking the input, forming batches and reopening for stats happen
  outside the timer. `BATCH_SIZE` is documents per commit (1–1,000,000).
  A failed run can leave earlier commits in place.
- `sequential ROOT COUNT REPEATS` starts at ID zero and wraps at the end.
  `random ROOT COUNT REPEATS SEED` samples with replacement: advance
  `state = state * 48271 % 2147483647` from the seed before each draw,
  then take `state % documents`. Use seeds 1–2,147,483,646. Both modes
  prepare the keys once and run one untimed pass on the same open index.
  Each repeat replays those keys. Timing includes `tallyho.get`, checking
  the returned ID and fields, counting body bytes, updating CRC32 and
  dropping the document. No query or key generation runs inside the timer.
  Use counts 1–1,000,000 and repeats 1–100,000.
- `verify ROOT REPEATS` warms up with one full `tallyho.verify` call,
  then times that API alone for 1–100,000 passes on the same snapshot.
  It reads all live IDs for the digest afterward.
- `compact ROOT` **rewrites the index** once. It times `tallyho.compact`,
  including its internal open. Separate sequential reads before and after
  check the document count and digest, warming the input first. Measure
  pre-compaction file sizes first. For independent compaction samples,
  start each from a fresh copy of the same prebuilt index.

`digest.body_bytes` and `digest.crc32` cover one pass. CRC32 starts at zero
and consumes each ID followed by its body in access order. The writer
reports the input digest. Compare it with a full sequential pass, verify
and compact; compare random results across builds at equal count and seed.
Every timed get pass must match its warm-up. These checks detect many
fixture or retrieval mistakes; they do not prove byte-for-byte equality.

These are warm elapsed times. The benchmark leaves the OS page cache in
place. External process CPU and peak RSS include setup, warm-up, validation
and any JSON decoding. Keep those measurements separate from the timed API
calls. Run each read mode against the same prebuilt index before compacting.

## Record block experiment

Keep [`WRITE_RECORD_BLOCKS`](../../storage/record-blocks.md) off by default. For short
bodies, blocks cut index size by 29% and median peak RSS during compaction
by 16%, but sequential and random gets took about 34× and 12× as long.
Even sequential `get` calls inflate the same block repeatedly. Writes,
verification and compaction also slowed down. For long bodies the enabled
writer emitted **no blocks**. Those results measure fallback overhead;
they tell us little about retrieving long records from shared blocks.

### Method

Two release builds differed only in `WRITE_RECORD_BLOCKS` (A off, B on,
4,096-byte limit). Blood 0.0.19 (`f147a5ac`), `--release --opt 3`,
identical dynamic dependencies (glibc 2.44), x86-64 Linux, shared CPU 6
with process affinity, tmpfs. These warm runs omit physical disk latency.
The measured prototype wrote `CURRENT` version `0x3` throughout. The
[manifest guard](../../storage/record-blocks.md#downgrading) was tested separately later.

| `corpus` profile | Documents N | Length argument | Tokens | Body bytes |
| --- | ---: | ---: | ---: | ---: |
| Short | 100,000 | 24 | 2,464,585 | 10,388,702 |
| Long | 2,000 | 1,024 | 2,068,529 | 8,522,206 |

For each seed-173 fixture, discard one warm-up pair, then run AB, BA,
AB, BA, AB, BA. Start each build in each pair with a fresh index.
Run each step in a separate process:

1. Write four equal commits (batch size N/4). Measure `open_index` via
   `--json` with `{"queries":[],"repeats":1}` using `open_ns`.
2. Run N sequential gets, N random gets with replacement (seed 173),
   then verify. Use one timed pass each after the built-in warm-up.
3. Compact once, then reopen in a new verify process. “Post-verify”
   times verification alone. Check document and segment counts, and
   compare every `--store` digest with independently computed body bytes
   and CRC-32 for the access order.

Logical file bytes include `CURRENT` and `LOCK` and were constant across
runs. Only B on short bodies produced `0x203` segments (all four before
compaction and both afterward). Every other segment was `0x3`.

| Profile | Stage | Segments | A bytes | B bytes | Change |
| --- | --- | ---: | ---: | ---: | ---: |
| Short | Write | 4 | 21,558,177 | 15,260,951 | −29.21% |
| Short | Compact | 2 | 20,736,233 | 14,439,297 | −30.37% |
| Long | Write | 4 | 9,467,789 | 9,467,789 | 0% |
| Long | Compact | 1 | 8,357,439 | 8,357,439 | 0% |

Each cell below shows the **median [minimum, maximum]** over six runs.
Times are milliseconds per step except for gets, which are microseconds
per get averaged over a pass. The get ranges describe variation between
pass averages. Peak RSS is the whole child process high-water mark
from `wait4`, converted from KiB to MiB, including untimed work.

### Short bodies

| Step | A time | B time | A peak MiB | B peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Write ms | 386.652 [375.440, 397.807] | 511.964 [488.873, 546.536] | 84.898 [84.859, 85.023] | 81.824 [81.824, 81.906] |
| Open ms | 21.963 [21.091, 22.785] | 22.157 [21.126, 23.194] | 36.139 [36.098, 36.273] | 36.238 [36.172, 36.316] |
| Sequential µs/get | 0.197 [0.185, 0.204] | 6.660 [6.484, 6.857] | 48.602 [48.484, 48.688] | 42.871 [42.730, 42.973] |
| Random µs/get | 0.777 [0.650, 0.892] | 9.131 [9.031, 9.357] | 48.617 [48.539, 48.707] | 42.939 [42.672, 42.969] |
| Verify ms | 96.530 [95.217, 96.796] | 118.151 [117.215, 121.234] | 57.928 [57.789, 58.000] | 52.201 [52.117, 52.215] |
| Compact ms | 456.330 [423.351, 479.703] | 574.249 [565.920, 592.183] | 153.227 [153.180, 153.258] | 128.250 [128.160, 128.328] |
| Post-verify ms | 91.722 [90.283, 93.422] | 114.293 [112.986, 129.277] | 61.154 [61.121, 61.273] | 55.471 [55.355, 55.559] |

### Long bodies

| Step | A time | B time | A peak MiB | B peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Write ms | 340.644 [337.843, 347.922] | 341.315 [337.588, 360.533] | 32.076 [32.035, 32.129] | 32.086 [32.027, 32.133] |
| Open ms | 3.815 [3.750, 3.844] | 3.776 [3.746, 3.858] | 11.109 [11.109, 11.109] | 11.059 [11.012, 11.133] |
| Sequential µs/get | 7.762 [7.725, 7.811] | 7.790 [7.712, 7.862] | 13.896 [13.840, 14.055] | 14.000 [13.945, 14.074] |
| Random µs/get | 7.904 [7.808, 7.987] | 7.811 [7.744, 8.018] | 13.902 [13.840, 14.051] | 13.982 [13.898, 14.062] |
| Verify ms | 79.977 [79.899, 80.787] | 80.102 [79.696, 80.343] | 19.650 [19.609, 19.703] | 19.645 [19.531, 19.652] |
| Compact ms | 366.304 [362.143, 371.640] | 366.188 [362.250, 371.752] | 69.814 [69.723, 69.945] | 69.885 [69.762, 69.965] |
| Post-verify ms | 68.779 [68.416, 69.337] | 68.813 [68.239, 69.103] | 18.605 [18.578, 18.652] | 18.568 [18.465, 18.621] |

## Storage and reader refresh benchmark

Build the native benchmark from the workspace root. The `--lifecycle`
entry runs one synthetic workload and writes a JSON object to stdout.

```sh
blood test bench/lifecycle_tests.blood
blood build --release --opt 3 measure.main -o ./bench-th
./bench-th --lifecycle short 10000 101
./bench-th --lifecycle long 2000 101
./bench-th --lifecycle short 100000 101
```

Use `short|long DOCUMENTS [REPEATS]` with 100–100,000 documents and
1–100,000 timed searches per phase (default 101). Each invocation creates a
fresh temporary index and removes the fixture on normal exit. Check the exit
status before using a result. Each process has its own allocator and RSS
high-water mark. Record the revision, Blood version and temporary filesystem.
A memory-backed directory can make durable commits much faster than disk.

### Workload

IDs run from `doc0` to `doc(N-1)`. Every tenth title is `Review migration`; the rest are `Review release`. Short bodies contain a revision marker, `database constraint`, a unique component and a group modulo 97. Long bodies add 32 copies of a ten-token sentence with a rotating shard number modulo 257. Both use the default analyzer.

The benchmark appends up to 1000 documents per commit, pins a reader, then replaces IDs 0, 100, 200, … in one commit, changing `original` to `revised`. It measures search on a fresh reader, forces full compaction, checks that the pinned reader still returns the original `doc0` and measures search again on another fresh reader. Finally it reloads the pinned reader and verifies the new generation, revised `doc0` and revised document count.

### JSON fields

All durations are nanoseconds. Index sizes sum the lengths of `CURRENT` and each external `seg-*.th` file once. `CURRENT` includes inline segments, and one pack file can hold several segments. The benchmark checks the directory count against `tallyho.segment_file_count(index)` at each phase, so a leftover file after compaction fails the run. Sizes exclude filesystem overhead, temporary files and unlinked files still held by mappings.

| Fields | Meaning |
| --- | --- |
| `profile`, `documents`, `repeats` | Effective arguments |
| `append_batches`, `append_ns`, `append_docs_per_s`, `append_bytes` | Commit count, summed commit time, integer documents per second and initial index size |
| `patch_documents`, `patch_ns`, `patch_docs_per_s` | Replacement count, commit time and integer documents per second |
| `patch_segment_bytes`, `patch_manifest_bytes`, `patch_bytes` | Bytes in new external files (including any spilled pack), full replacement `CURRENT` length and their sum. An inline patch without a spill has zero `patch_segment_bytes`. This estimates published bytes; `patched.bytes - append_bytes` gives net growth. |
| `patched`, `compacted` | Search measurements described below |
| `compact_ns`, `reclaimed_bytes` | Time in `compact` and signed `patched.bytes - compacted.bytes`. Negative means growth. Disk blocks can remain allocated until readers close. |
| `pinned_matches`, `refresh_ns` | Matches for `revised` on the old reader after compaction (must be zero), then time in `reload_if_changed` |
| `pinned_rss_kib`, `refreshed_rss_kib`, `peak_rss_kib` | Linux process RSS after the pinned check and after refresh, plus process high-water mark through refresh, in KiB. Unavailable `/proc/self/status` values are null. |

Commit timings exclude corpus generation. Each search object contains `segments` (logical segment count, including inline and packed segments), `bytes` (index size), `open_ns` and `first_query_ns`. Add the two timings for elapsed time from opening to the first result. The OS page cache stays warm. The pre-parsed `migration` query uses `tallyho.search` with limit 10 and exact `matches` (one in ten, rounded up). The first search warms the reader. `p50_ns`, `p95_ns` and `p99_ns` use nearest ranks over the next `repeats` calls. Result checks and sorting occur outside the timed calls.
