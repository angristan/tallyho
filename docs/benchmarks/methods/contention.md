# Measure reader freshness under writes

Use the optional [contention driver](../../../tests/contention.blood) to
compare two ways of refreshing a pinned reader. The driver starts two
writers and one to eight readers in a single process. Each reader
opens the same starting snapshot before anyone can commit.

- **Poll before searching** (the default). Try the shared lease with
  `try_reload_if_changed` on each request. When a writer holds the
  lease, serve the previous generation immediately. Repeated `.Busy`
  results can keep serving an old snapshot for the entire run.
- **Queue a refresh** (`"queued": true`). Use
  [`with_reload`](../../indexing/live-readers.md#serve-the-old-view-while-preparing-a-reload)
  to stage the next view on a worker. Serve at least one request on
  the pinned view. Stop after a request when preparation finishes,
  both writers have returned or the sample limit is reached. Join and
  install before the next group. A slow join can delay the next request.
  Lease acquisition has no fairness guarantee.

Both modes cycle through the same list of counted queries. Readers
start at successive positions in the list. Each fetches the first hit,
if any, on the same view. `--parallel` selects `search_parallel` in
either mode. It shares the task pool with writers and refreshes.
Use at least `readers + 2` workers for polling and `2 * readers + 2`
for queued refresh. These are minimum pool sizes. Give broad searches
room to run and measure the CPU cost.

## Run on a disposable index

Start with a quiescent, **untyped** index and a JSON request. The
request must fit in 32 MiB. Supply 1–16 queries with no offset and
limits of 1–100, and 2–1,000 nonempty batches with the same analyzer
as the index. Each entry in `queries` is a query object. The driver
rejects [unknown query keys](../../../tests/query_input.blood), including
an extra `query` wrapper. An empty object requests all documents.
Use each affected ID only once across all batches,
including deletes. Each batch must fit in 16 MiB after the driver
re-encodes it as JSON, including default fields. Keep it small enough
to publish a single segment. Do not compact or run other publishers.
The driver checks for consecutive generations and can fail after
publishing part of a run. Discard the copy even on success.

This example uses `th` from the [CLI build](../../../README.md#use-the-cli)
and `jq`. A two-batch run checks the wiring. Use a longer schedule
to measure overlap.

```bash
set -eu -o pipefail
th=$(nix-build --no-out-link default.nix)/bin/th
out=$(nix-build --no-out-link bench.nix --argstr driver contention)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
echo '{"documents":[{"id":"x"},{"id":"y"}]}' | "$th" commit "$tmp/base"
# Check that a malformed second query fails before publishing either batch.
cp "$tmp/base/CURRENT" "$tmp/before"
rc=0
BLOOD_THREADS=4 "$out/bin/contention-static" "$tmp/base" 1 \
    > "$tmp/rejected" <<'JSON' || rc=$?
{"queries":[{},{"query":{"limit":1}}],
 "batches":[{"documents":[{"id":"x","stored":"changed"}]},{"deletes":["y"]}]}
JSON
test "$rc" -eq 2
test ! -s "$tmp/rejected"
cmp "$tmp/before" "$tmp/base/CURRENT"
for queued in false true; do
  cp -a "$tmp/base" "$tmp/index-$queued"
  jq -nc --argjson queued "$queued" '{
    queued:$queued, queries:[{limit:1}],
    batches:[{documents:[{id:"x",stored:"changed"}]},{deletes:["y"]}]
  }' | BLOOD_THREADS=4 "$out/bin/contention-static" "$tmp/index-$queued" 1 \
      > "$tmp/$queued.json"
  jq '{queued,before,after,readers:[.workers[2:][] |
       {overlapping,truncated,final_generation,final_documents}]}' "$tmp/$queued.json"
done
```

Require exit status zero and a complete report. The driver checks
the final documents, generation order, live counts, progress of
successful refreshes and convergence of every reader. Replay the edits
in generation order against a separate set of expected IDs to check
the reported match counts. The driver checks the page size, generation
and first stored ID. It omits result IDs from the report, so the counts
alone cannot establish which documents matched.

## Read the timings

All timestamps are monotonic nanoseconds relative to one origin just
before worker dispatch. `joined_ns` includes startup, the concurrent
work and final reader catch-up. The driver then reopens the index
and checks the report and affected IDs outside the timer. The first
two `workers` publish even and odd batch
numbers respectively, starting at zero. Sort their `writes` by
`generation` to recover publication order. A later generation can
return first.

- `commit_ns` includes waiting for the exclusive lease, staging and
  syncs. The driver times successful lock, file sync and directory sync
  calls separately. It keeps the first 64 intervals of each kind per
  write, plus full counts and elapsed totals. Compare counts with the
  interval lengths before reconstructing overlap. The two writers'
  elapsed times can overlap.
- `overlapping` counts reader samples intersecting a commit, including
  time waiting for the lease. Intervals are half open. An intersection
  alone does not establish lock contention. For throughput, count reads
  **ending** from the first commit start up to but excluding the last
  commit return. Divide by the duration of that interval. Exclude runs
  with a `truncated` reader (8,192 samples while writers were still
  pending) or no overlap from paired throughput comparisons.
- `end_ns - start_ns` on a sample covers the poll, search and optional
  lookup. Both modes include query selection in `search_ns`. Queued
  samples have `status: "pinned"` and zero `reload_ns`.
  In `refreshes`, `first` and `count` identify these samples,
  `served_ns` ends the callback and `end_ns` includes joining and
  installing. A full cycle starts at the reader's `start_ns` or the
  preceding sample's end. End the last cycle at `stopped_ns` to
  account for the final join. `caught_up_ns` includes waiting for both
  writers and checking the final generation.
- Count generation advances separately from reloads. A polling sample
  with `status: "reloaded"` or a queued refresh with `reloaded: true`
  can represent a full reopen at the same generation.
- At each sample start, compare the served generation with the largest
  generation whose commit returned strictly earlier. Bound the lag
  below by zero. Measure staleness from the earliest such return
  **above** the served generation, or report zero when there is none.
  A commit can become visible before its return. These measurements
  describe completed writes and are lower bounds on publication lag.
