# Measure ANN recall, latency and storage

See [0.8 results](benchmarks/ann-08.md) for the adaptive default, fixed
controls, mapped reader startup and grouped passage retrieval.

For the [256-dimensional storage comparison](benchmarks/recall.md#storage-at-100000-vectors),
use `./bench-th --compact 100000 100`. The optional arguments are the
document count (100–100,000, default 10,000) and query count (1–256,
default 32). This workload uses the clustered generator below, independent
F64 and I8 indexes and batches of up to 10,000. Build time includes
generation and encoding. It discards one warmup, then replays identical
probes for each exact scan and four fixed-breadth reranked searches
of a quantized graph on the I8 index. `vs_f64` measures the combined loss; `vs_i8`
isolates graph misses. `worst` is the minimum overlap count on a single
top-ten page. `ann.sidecar_bytes` includes `ann.graph_bytes`.

The [earlier measurements](benchmarks/ann.md) cover fixed breadth and
owned graph loading. The current workload adds adaptive searches and
uses mapped loading for fresh readers. Start with the
[benchmark toolchain and local packages](benchmark.md#prepare-the-workspace).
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
previous [sidecar](ann.md), then `sync_ann` on the owned cache.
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
  with and without reranking, plus the [adaptive default](ann.md#candidate-limits-and-filters)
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
