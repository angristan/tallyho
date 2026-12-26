# Storage and reader refresh benchmark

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

## Workload

IDs run from `doc0` to `doc(N-1)`. Every tenth title is `Review migration`; the rest are `Review release`. Short bodies contain a revision marker, `database constraint`, a unique component and a group modulo 97. Long bodies add 32 copies of a ten-token sentence with a rotating shard number modulo 257. Both use the default analyzer.

The benchmark appends up to 1000 documents per commit, pins a reader, then replaces IDs 0, 100, 200, … in one commit, changing `original` to `revised`. It measures search on a fresh reader, forces full compaction, checks that the pinned reader still returns the original `doc0` and measures search again on another fresh reader. Finally it reloads the pinned reader and verifies the new generation, revised `doc0` and revised document count.

## JSON fields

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
