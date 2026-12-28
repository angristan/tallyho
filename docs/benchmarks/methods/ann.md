# Measure ANN recall, latency and storage

The [million-vector study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/ann-014.md) compares serial and
parallel opening. The [capacity study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/ann-011.md) measures
updates, large deletions, memory use and recall. See the [archive](../README.md#historical-measurements)
for earlier runs.

For the [256-dimensional storage comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/recall.md#storage-at-100000-vectors),
use `./bench-th --compact 100000 100`. The optional arguments are the
document count (100–100,000, default 10,000) and query count (1–256,
default 32). This workload uses the clustered generator below, independent
F64 and I8 indexes and batches of up to 10,000. Build time includes
generation and encoding. It discards one warmup, then replays identical
probes for each exact scan, four fixed-breadth reranked searches and
the adaptive default on a quantized graph over the I8 index.
`vs_f64` measures the combined loss; `vs_i8`
isolates graph misses. `worst` is the minimum overlap count on a single
top-ten page. `ann.sidecar_bytes` includes `ann.graph_bytes`.

The [earlier measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/ann.md) cover fixed breadth and
owned graph loading. The current workload adds adaptive searches and
uses mapped loading for fresh readers. Start with the
[benchmark toolchain and local packages](search.md#prepare-the-workspace).
It generates synthetic data locally. Omit the output directory to use
temporary files that the benchmark removes on exit.

## Run without CLI dispatch

```sh
TALLYHO_ANN='all clustered 140 4' blood test --release --show-output \
  bench/ann_tests.blood -k 'run synthetic ANN workload'
```

The test prints a JSON object alongside Blood's test output. Omit `-k` to
also exercise both graph formats, updates, deletes, interrupted runs and
reader validation. Without the environment variable the workload test
only checks argument validation.

## Run the benchmark binary

Each successful invocation writes one JSON object on stdout. Bad arguments
give exit status 2 and a failed measurement gives 1.

```sh
blood build --release --opt 3 measure.main -o ./bench-th
./bench-th --ann all clustered 140 4
./bench-th --ann all clustered 10000 100 > clustered.json
./bench-th --ann all uniform 10000 100 > uniform.json
```

Arguments are positional: `--ann [MODE [DISTRIBUTION [DOCUMENTS [QUERIES [OUTPUT]]]]]`.
Defaults are `all clustered 10000 100`. Choose `exact`, `full`, `quantized`
or `all`; `clustered` or `uniform`; 100–100,000 documents; and 1–10,000
queries per filter setting. Each graph mode also runs exact search to
establish ground truth. The exact-only mode skips graph creation.

## Reuse a million-vector fixture

`--ann-scale` runs one phase per process. Use a fresh private directory
on a filesystem with advisory locks and space for the index, sidecar
and temporary replacements. The following example uses GNU `cp` and
`jq` for the two copies and the caller's receipt. Run it in an empty
directory with `bench-th` available there, or set `bench_bin` to the
absolute path of the executable. After the [Nix build](search.md#prepare-the-workspace),
use `bench_bin="$bench/bin/bench-static"` for the static Linux binary.
The example keeps the JSON reports and removes the fixtures.
Set `total=33768` before the block for a smaller trial that still
exercises sign screening and selective filters.

```sh
(
set -eu
umask 077
total=${total:-1000000}
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
run() { "${bench_bin:-./bench-th}" --ann-scale "$@"; }
run index "$scratch/base" "$((total - 1000))" > index.json
run build "$scratch/base" > build.json
cp -a --reflink=auto "$scratch/base" "$scratch/full"
cp -a --reflink=auto "$scratch/base" "$scratch/edited"
run grow "$scratch/full" "$total" > grow.json
run churn "$scratch/edited" 100 > churn.json
run uniform "$scratch/uniform" "$total" > uniform-index.json
run build "$scratch/uniform" > uniform-build.json
for name in full edited uniform; do
  dir=$scratch/$name
  run exact "$dir" 100 > "$name-exact.json"
  run search "$dir" > "$name-mapped.json"
  run owned "$dir" > "$name-owned.json"
  run checkpoint "$dir" > "$name-checkpoint.json"
  jq -c '.checkpoint' "$name-checkpoint.json" |
    run reopen "$dir" > "$name-reopen.json"
  run open "$dir" > "$name-open.json"
  jq -c '.checkpoint' "$name-checkpoint.json" |
    run open-receipt "$dir" > "$name-open-receipt.json"
done
)
```

- `index` (clustered) and `uniform` create 1,500–1,000,000 projected
  384-dimensional I8 vectors in batches of up to 10,000. They use
  the two distributions described below with separate sample numbers:
  initial rows start at 0, replacements at 1,000,000 and held-out queries
  at 2,000,000. `build` uses `neighbors=5` and `ef_construction=80`.
  The base layer allows ten links per node and upper layers allow five.
  This keeps the million-slot quantized graph within the storage limits.
- `grow` takes the new total, adding at most 10,000 rows before any
  churn. `churn` replaces ten even IDs and deletes the next ten odd
  IDs per commit, up to 100 rounds in total. Each of the two groups
  may affect at most 10% of the original rows. Replacements reuse
  graph slots, so `churn` can start at one million. `steps` separates commit
  from refresh time and reports how many vectors the reader reused.
- `prune DIR PERCENT` deletes 25, 50, 75 or 90 percent of an unedited
  fixture in one commit, refreshes the reader and saves its graph.
  The original count must be divisible by 10,000. Within each 10,000-ID
  block the test deletes exactly that many percent of **every** bucket,
  selecting IDs where `(37 * floor(id / 100) + id % 100) % 100 < PERCENT`.
  Use a separate copy for each percentage. A pruned fixture supports
  search, sync and recovery; it rejects more growth, churn or pruning.
- `exact` takes 1–1,000 queries per setting: all buckets, ten consecutive
  buckets and one bucket. The bucket is the original ID number modulo
  100; the lower bound rotates with the query number. Each scan verifies
  its expected population. The driver atomically saves the top ten IDs
  with a checksum of the generation, fixture state, query count and
  winners in `truth.json`. Regenerate it after mutations.
- `search` maps and synchronizes the sidecar. `owned` loads it into
  memory. `checkpoint` performs ordinary sync and saves a verified pair;
  `reopen` requires the matching [trusted receipt](../../retrieval/ann.md#reuse-a-verified-pair)
  on stdin. The `search`, `owned` and `reopen` phases open the index
  first to time `open_ns`, `load_ns` and `sync_ns` separately.
  For a direct measurement, run
  `open` or pass the same receipt on stdin to `open-receipt`. Both time
  the entire `open_ann` call in `open_ann_ns`, including the graph map
  before the index open. Those runs leave the three separate timers at zero.
  All five search phases run fixed `ef=100`, adaptive `ef=100`
  and fixed `ef=1000`, in that order, with reranking. `first_ns` is
  the first fixed query. Compare `pages_blake3` across processes: it
  covers each page's length followed by ordered IDs and binary64 scores.
  `sign_queries` and `filtered_queries` count uses of each optimization;
  `sign_seeds` and `filtered_slots` sum their work across queries.
- If committed edits outlive the last graph save, `sync` reconciles and
  republishes it. Several missed commits can change insertion order.
  Even one missed commit can change the order of the ID and digest
  table without changing the graph. Use `sidecar_blake3` to check
  byte identity and `pages_blake3` to compare returned results.
  `index_bytes` counts `CURRENT` plus the referenced external files,
  counting each pack once. `segments` counts logical segments.
  `rss_anon_kib` and `rss_file_kib` sample Linux resident memory while
  the reader is open, after the operation. They need not sum to the
  process high-water mark. Missing readings are null.
  `orphan_segments` counts extra regular files with canonical segment
  names. The driver never removes them. Search phases take a shared
  directory lease; all other phases require an exclusive lease. A
  conflict fails immediately. Keep other writers out of the fixture.

Use `parallel` and `parallel-receipt` in place of `open` and
`open-receipt` to time [the scheduler API](../../retrieval/ann.md#open-large-sidecars-with-a-scheduler).
The report retains the corresponding serial phase name. `parallel_api`
records the requested scheduler width, including one when testing serial
fallback. It does not count threads used. Set `BLOOD_THREADS` explicitly
for a reproducible comparison. All four phases check the same nine
search configurations against the saved exact pages.

### Check churn at capacity and bulk deletions

To exercise the additional [0.11 cases](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/ann-011.md), keep
`total=1000000` and add this block after `run grow` in the subshell
above. Each case starts with a separate copy. Process one at a time
to limit disk use.

```sh
for state in peak prune25 prune50 prune75 prune90; do
  dir=$scratch/$state
  cp -a --reflink=auto "$scratch/full" "$dir"
  case $state in
    peak) run churn "$dir" 100 ;;
    *) run prune "$dir" "${state#prune}" ;;
  esac > "$state-update.json"
  run exact "$dir" 100 > "$state-exact.json"
  run search "$dir" > "$state-mapped.json"
  run owned "$dir" > "$state-owned.json"
  run checkpoint "$dir" > "$state-checkpoint.json"
  jq -c '.checkpoint' "$state-checkpoint.json" |
    run reopen "$dir" > "$state-reopen.json"
  rm -r -- "$dir"
done
```

An optional [independent Blood program](../../../tests/ann_exact.blood)
computes the exact answers without reading Tallyho data. It expects
the default sizes and 100 queries. From the repository root, set
`results` to the directory containing the eight `*-exact.json`
reports. The check compares all three page digests for every state.
Run in Bash with GNU `diff` and `jq`:

```bash
(
set -eu
ref=$(nix-build --no-out-link bench.nix --argstr driver ann_exact)
answers=$("$ref/bin/ann_exact-static")
for state in full edited peak uniform prune25 prune50 prune75 prune90; do
  expected=$(printf '%s\n' "$answers" | awk -v state="$state" '$1 == state { print $3 }')
  actual=$(jq -er '.runs[].pages_blake3' "${results:?}/$state-exact.json")
  test "$(printf '%s\n' "$expected" | wc -l)" -eq 3
  diff <(printf '%s\n' "$expected") <(printf '%s\n' "$actual")
done
)
```

To check overflow, replacement and recovery through `th`, use the
[capacity procedure](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/ann-09.md#reproduce-the-capacity-check)
with the current CLI and compare its successful `sync-ann` times at
both starting sizes.

## Measure a fresh reader

Pass a **new directory** as the last argument to retain the final index
and selected sidecars. Use `--ann read MODE DISTRIBUTION OUTPUT` to
open the index after both mutations and issue the first unrestricted
query. Each invocation starts a new process. GNU time prints peak RSS
on stderr. Set `time_bin` to its location if it is installed outside
`/usr/bin`. Run the following in a fresh shell and exit it after the
last reader to remove the index.

```sh
set -eu
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
./bench-th --ann all clustered 100000 100 "$scratch/study" > study.json
for mode in exact full quantized; do
  for i in 1 2 3; do
    "${time_bin:-/usr/bin/time}" -f 'peak_rss_kib=%M' ./bench-th --ann read "$mode" \
      clustered "$scratch/study" > "reader-$mode-$i.json"
  done
done
```

`open_ns` covers opening the typed snapshot. Graph readers also report
`load_ns` for mapping and validating the sidecar and `sync_ns` for
reconciling it with the snapshot. The driver requires the graph to stay
mapped. `first_ns` measures the first search (graph: fixed `ef=200`
with exact reranking). Check that `hits` stays identical across repeated
reads of each mode. The reader checks the first replaced vector, first
deleted ID, graph variant and absence of pending graph edits. It does
not verify the entire synthetic corpus.

Use `--ann read-adaptive full clustered "$scratch/study"` or substitute
`quantized` to time the default search as the first query in a new
process. `read-fixed` holds the same `ef=100` budget with adaptation off.
Graph reports include `ef`, `adaptive`, `breadth` and `exact_fallback`.
Compare the fixed `read` runs (`ef=200`) when checking rankings against 0.7.

Reader peak RSS includes resident mapped pages and sync buffers. Timing
the build process instead includes typed indexing, exact reference
calculations, serialization and allocator retention. Use `graph_bytes`
for encoded graph size. Record the revision, Blood flags, hardware
and filesystem. Use hundreds of queries or more to study tail latency.

## Workload

Each vector has 48 dimensions. Deterministic Park–Miller streams generate
uniform coordinates in the cube `[-1,1]`. The clustered workload adds
1.2 times that noise to one of 64 deterministic center vectors. The
uniform control uses the noise alone. The fixture reserves distinct
sample numbers for initial documents (from 0), replacements (from
100,000) and queries (from 200,000). Queries are never inserted.
Every document has a stable ID, a projected stored embedding and a
keyword group assigned by ordinal modulo seven.

1. **Build:** commit the typed corpus and build the selected graphs with
   `neighbors=12` and `ef_construction=80`. `full` stores binary64
   coordinates; `quantized` uses one byte per coordinate.
2. **Update:** replace the vectors at ordinals `20j` for
   `0 <= j < floor(DOCUMENTS / 20)`.
3. **Delete:** delete the disjoint set at `20j + 1` for the same range.

Each phase opens the committed snapshot and computes fresh exact cosine
top-10 results with `knn`, first unrestricted and then with a rotating
group filter matching about one seventh of documents. It reuses the same
queries for both graph modes. Update and delete call `load_ann` on the
previous [sidecar](../../retrieval/ann.md), then `sync_ann` on the owned cache.
The benchmark validates the
live count and expected upserts, deletes and unchanged vectors. It rejects
duplicate hits, hits in a different group and hits on the deleted IDs.

## Read the report

- `phases[].typed_commit_ns` times the shared typed build or mutation,
  excluding fixture generation. `index_bytes` sums the lengths of live
  segment files and `CURRENT`. Each run reports `open_ns` separately.
- `build_or_sync_ns` measures `build_ann` or `sync_ann` on the open index,
  including the snapshot scan and changed graph operations. Exact has
  zero additional build cost. Sidecar load and save are outside these
  timers. `sidecar_bytes` is the complete saved length. `graph_bytes`
  subtracts the THA v1 header, packed count, fixed-width packed IDs,
  per-ID digests and checksum, leaving the encoded graph including any
  retired routing nodes.
- `timings[]` groups results by `filtered`, `ef`, `rerank` and `adaptive`.
  Exact uses `ef=0`. Each graph runs fixed breadth 10, 64, 100, 200 and 1,000
  with and without reranking, plus the [adaptive default](../../retrieval/ann.md#candidate-limits-and-filters)
  (`ef=100`, reranked). The matched reranked pair runs fixed first for
  unfiltered queries and adaptive first for filtered queries. Fixed runs
  can underfill after filtering.
- `mean_breadth` averages requested graph candidates. `fallbacks` counts
  exact fallbacks, included in recall and latency. `returned` sums hit
  counts. `worst` is the smallest single-query overlap count with exact
  top ten.
- `recall_at_k` is the sum of ID overlaps with the matching exact top ten
  divided by `10 * QUERIES`. Missing slots count against recall. Compare
  fixed runs at the same `ef`; reranking can reorder candidates but cannot
  recover missing IDs. At `ef=10` there is no extra candidate pool for reranking.
- `total_ns` sums timed search calls. `p50_ns`, `p95_ns` and `p99_ns` use
  nearest ranks on those same calls, including the first. Query creation,
  validation, overlap counting and JSON output are outside the timer.
  Exact runs first and may warm caches for subsequent runs. These are
  sequential, single-process measurements on synthetic data.
