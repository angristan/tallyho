# Search a typed snapshot with HNSW

Build one `Ann` reader per field, model and dimension count. Reuse it across
requests to amortize the initial scan. The typed index holds the original
[embedding frames](hybrid.md) and determines which documents are live.
The graph supplies approximate candidates.

## Try the CLI

Create the two-document `demo` index from the [exact search example](hybrid.md#try-the-cli).
Keep the graph outside the index. The CLI requires a `.ann` suffix.

```sh
./th build-ann demo demo.ann <<'JSON'
{"field":"dense","model":"example/v1","dimensions":2,"quantized":true}
JSON
./th ann-knn demo demo.ann <<'JSON'
{"query":{"embedding":{"field":"dense","model":"example/v1","values":[1,0]},"k":1},
 "search":{"ef":20,"rerank":true}}
JSON
./th ann-hybrid demo demo.ann <<'JSON'
{"query":{"lexical":{"clauses":[{"field":"body","text":"kitten"}]},
          "embedding":{"field":"dense","model":"example/v1","values":[1,0]},
          "window":2,"k":2}}
JSON
./th sync-ann demo demo.ann
```

The nearest hit is `b`; fusion ranks `a` first. The last command reports
two unchanged vectors. `build-ann` and `sync-ann` replace the cache.
Query commands map, verify and sync the cache without saving.
Each invocation pays those costs. Use the library for repeated queries.
See [serial and parallel opening at one million vectors](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/ann-014.md)
for measurements with and without a trusted receipt.

## Reuse a reader in Blood

```blood
let options = tallyho.HnswOptions { field: "dense", model: "example/v1", dimensions: 2 }
let reader = tallyho.build_ann(tallyho.open_index(root)?, options)?
defer tallyho.close_ann(move reader)
let vector = tallyho.Embedding { field: "dense", model: "example/v1", values: [1.0, 0.0] }
let search = tallyho.AnnSearch { ef: 200, rerank: true }
let page = tallyho.ann_knn(reader, tallyho.KnnQuery { embedding: vector.clone(), k: 10 }, search)?
let hybrid = tallyho.ann_hybrid(reader, tallyho.HybridQuery {
    lexical: tallyho.Query { clauses: [tallyho.Clause { field: "body", text: "kitten" }] },
    embedding: move vector, window: 100, k: 10, vector_weight: 2.0
}, search)?
tallyho.save_ann(cache_path, reader)?
```

Use `ann_index(reader)` for exact searches and document lookups on the same
snapshot. `ann_options`, `ann_count` and `ann_changes` report the graph
configuration, live vector count and last operation's upserts, deletes and
unchanged vectors.

## Candidate limits and filters

`AnnSearch` defaults to `ef: 100`, `rerank: true`, `adaptive: true`.
Choose `1 <= k <= ef <= 10000` for `ann_knn` or
`1 <= k <= window <= ef <= 10000` for `ann_hybrid` with vectors enabled.
The defaults are `k: 10` and `window: 100`. The query embedding must match
the graph's field, model and dimensions.

- **Adaptive reranking:** For ordinary traversal over `n` live vectors,
  request the larger of `ef` and `floor(sqrt(8 * n))`, capped at `n`.
  With filters and `n > ef`, sample up to 64 evenly spaced graph slots
  and increase breadth by the fraction rejected, up to twice the base,
  `n` or 10,000, whichever is smallest.
  Rerank up to `ef` eligible candidates by exact cosine from the
  [stored coordinates](hybrid.md#coordinate-precision).
- **Fixed reranking:** Set `adaptive: false` to request `min(ef, n)`
  graph candidates and rerank the eligible ones.
- **Graph scores:** Set `rerank: false` for the same fixed breadth even
  with `adaptive: true`. Quantization can affect the reported scores.

Traversal can cross filter boundaries. The adapter checks live IDs,
`tags`, `tag_filters`, `ranges`, `allowed_ids` and the embedding model
against the pinned snapshot before spending the scoring budget. The
inclusive `min_cosine` applies **after** scoring. Ties favor ascending ID.
A hybrid hit can lose vector evidence and keep its lexical contribution.

Adaptive reranking can skip or retry the graph search:

1. If `n > ef` and explicit `allowed_ids` contains at most `ef` distinct
   IDs, score those IDs directly with all other filters, skipping the graph.
2. If the scan is incomplete and yields fewer than `k` qualifying hits
   (`window` for hybrid), discard it and scan the snapshot with the
   same filters and score floor. This can cost a full exact search.
   Ordinary traversal is complete if it examines
   every live vector. A [selective scan](#large-quantized-graphs) only
   needs to examine every eligible vector. The same retry applies if
   the graph order would exceed the 16 MiB retained-ID budget before
   shorter winners arrive.
   Exhaustive scoring starts with a fresh heap and the same byte limit.

Fixed and raw kNN can underfill even when enough matches exist. A full
page in any mode can still miss better neighbors. Use `knn` for exhaustive
results and a total. Use separate graphs for security boundaries that
require independent traversal, timing or recall.

`AnnPage.breadth` reports the number requested from the graph, including
before a fallback. It is zero for direct IDs, an empty graph or a
selective scan with no eligible vectors.
`exact_fallback` flags direct ID scoring or a full retry. `candidates`
counts qualifying hits from the final path before trimming to `k`; it
can exceed `ef` after fallback. Breadth does not measure nodes visited.

`ann_hybrid` uses the same [rank or score fusion](hybrid.md#ranking-and-filters)
and optional preferences as `hybrid_search`. Put shared filters in `lexical`. Lexical
clauses and nodes apply only to text. A document without a matching vector
can still win on lexical evidence. `HybridPage.candidates` counts the union
of the two windows. Each branch has a 16 MiB budget for retained IDs.
Sync measures the longest live ID, including documents without vectors.
An append can raise this bound but never lowers it, even if the longest
ID disappears. If the bound times `window` fits the budget, the lexical
branch can use `top_k`. Otherwise it scans ranked matches and checks the budget as
each hit enters the heap. Stored-only fields can require a record read
for each eligible candidate.

### Large quantized graphs

Adaptive reranking can use a table of coordinate signs. It requires a
quantized graph with at least 32,768 physical slots and 128 dimensions.
The table must fit both a 64 MiB allowance and the remaining graph
budget. Tallyho reserves space in blocks of 4,096 slots, charging each
row for a power-of-two number of 64-bit words. The table is built in
memory from graph codes. Appends extend it and a recycled slot gets
fresh signs. Pruning invalidates it and the reader rebuilds it if
eligible. Both paths below use a quantized query to select candidates,
then rerank them with the original query and the stored coordinates.
Fixed and raw searches keep their ordinary routing.

- **Selective filters.** With one to four conditions in total across
  `tags` and `ranges`, and no `tag_filters` or `allowed_ids`, Tallyho can
  intersect column masks first. The usual limit is two physical rows
  per live vector. When every live document has a vector in this graph,
  Tallyho allows up to 16 rows per live vector, capped at two million
  rows. Count all rows in segments with at least one live document.
  This keeps masks available after large deletions, before the next
  index compaction. The limit covers one bit per physical row.
  Allow extra memory for segment headers, the final partial word of
  each mask and a temporary mask when intersecting sparse tags.
  If at most one eighth as many rows match as there are live vectors, Tallyho
  scores every eligible live graph code, retains up to `ef` and
  reranks those candidates using stored coordinates.
  `filtered_slots` counts the codes scored. `breadth` counts the retained
  candidates. If `filtered_slots <= ef`, reranking covers every eligible
  vector. Even a short page then needs no retry. Otherwise quantization
  can cause the scan to miss a neighbor.
- **Sign screening.** Otherwise, score each slot by the number of signs
  that disagree with the query. A disagreement costs three when the
  query code differs from its zero point by at least 64. Use up to
  four times the breadth as starting points, or sixteen times with
  filters, capped at 32,768. Ties use slot order. `sign_seeds` counts
  these selections, which may include retired slots and overlap the
  ordinary greedy entry. Graph traversal and reranking determine the
  hits. If over half the slots tie at the selection boundary, Tallyho
  uses the ordinary graph search. The screening pass reads the whole
  sign table and needs two scratch bytes per slot plus a histogram.

`sign_seeds` and `filtered_slots` are optional and mutually exclusive.
They describe the initial search even when it needs a retry.
Compare recall and latency against `knn` on your own distribution.
Narrow filters can also make exact search cheaper, since it can use
the same column masks.

## Grouped conversation search

For [conversation retrieval](conversations.md#read-the-evidence), an active
`ann_passages` vector branch requires `rerank: true` and
`1 <= k <= ef <= 10000`. Only adaptive reranking can skip traversal
for short explicit allow-lists.
The initial budget counts passages. The target counts distinct sources:
`k` for vector-only search or `window` for hybrid. An exact-code preference
raises the vector-only target to at least `min(8, window)`. Scope and shared filters
also apply to refinement, fallback and context.

In **both** adaptive and fixed modes, a partial scan with too few sources
triggers an exact vector scan. If the partial scan meets the target,
Tallyho rescores all eligible vectors in the shortlisted sources
to find each source's best passage and optional `second_match`.
Refinement can recover a missed exchange within a source, but cannot
add a missed source.
Even a complete scan may revisit sources to recover a runner-up after
pruning. `PassagePage.exact_fallback` flags a full fallback or direct ID
scoring. Refinement alone leaves it false. `candidates` counts distinct
sources in the union of the branch windows.

## Refresh and recovery

A reader stays pinned across commits and compaction. Between requests,
pass the pair back to `refresh_ann` with the original disk root:

```blood
let first = tallyho.build_ann(tallyho.open_index(root)?, options)?
// After serving requests, end all borrows of first.
let next = tallyho.refresh_ann(root, move first)?
defer tallyho.close_ann(move next)
let changes = tallyho.ann_changes(next)
let reused = tallyho.ann_reused(next)
```

**Refresh consumes the pair even on error.** Close only the returned
reader. If refresh fails, reopen the index and build or sync again.
If you must keep serving the previous snapshot on failure, prepare a
separate pair before closing the old one.

The [disk reader checks](../indexing/writer.md#readers-and-merges) determine how
much of the graph can be reused:

- With an unchanged snapshot, all live vectors count as reused.
- On a verified append, Tallyho checks deletions and decodes embeddings
  only for the final live rows in the new segments. A delete followed by
  a reinsertion across missed commits uses the reinserted document.
  Graph maintenance can still include pruning.
- A full reopen, for example after index compaction, resynchronizes
  against the entire snapshot. Reuse counts as zero even if every
  vector checks out unchanged.

`ann_reused` counts the subset of `ann_changes(reader).unchanged` kept
without decoding. Replacing a document with identical coordinates can
increase `unchanged` without increasing `ann_reused`. A build or full
sync reports zero reused vectors.

**At capacity, replace or delete before growing.** Sync first retires
all changed and removed vectors in the batch. It then reuses available
[graph slots](hnsw.md#mutations-and-storage). A replacement at 1,000,000
live vectors fits. If the final count for this field and model exceeds
1,000,000, synchronization fails with `Limit`. The typed index can
already contain the write. Reduce the count and sync again from the
last saved graph. Graph accounting and serialized size limits still apply.

Tallyho prunes before inserting if the final live count is at most 75%
of the old physical count, or if fewer than half the slots are live
before pending insertions. This synchronous pass relabels survivors
and repairs links. Rebuild with `build_ann` to discard graph history.

## Open a saved cache

```blood
let reader = tallyho.open_ann(root, cache_path)?
defer tallyho.close_ann(move reader)
let mapped = tallyho.ann_mapped(reader)
```

`open_ann` calls `map_ann`, opens the typed index and calls
`sync_mapped_ann`. To supply your own index, pass `move index, move file`
to `sync_mapped_ann`. It consumes both inputs even on error. If you skip
sync, call `close_ann_map(move file)` to release the `AnnMap`.

`map_ann` requires a regular file and rejects a symlink at the cache path.
It checks the BLAKE3 trailer, the [graph frame](hnsw.md#mutations-and-storage)
including every coordinate and link, and agreement between live graph IDs
and the digest table. Only sync establishes agreement with the snapshot.
The reader owns graph IDs, lookup tables, offsets and inverse norms.
It reads coordinates and links directly from the read-only mapping.
When every graph node is live and IDs line up in both tables, it also
reads digests from the mapping, retaining one four-byte offset per slot.
A graph mutation or detachment materializes the digest table. An owned
load, a different ID order or retired nodes use the full table.

**Never edit or truncate a mapped file in place.** Atomic replacement or
removal leaves existing readers pinned to the original file. `ann_mapped`
means the complete verified graph can still be saved directly from its
mapping. A metadata-only edit can preserve it. After a graph edit it
stays false even if the reader still uses the mapping. The reader owns
new coordinates and copies a node's links when editing them. Pruning
rewrites links but retains the original coordinates. The old file can
occupy disk space until the last mapped slot is replaced or pruned, or
you close the reader. `close_ann` releases the snapshot and any mapping.

`detach_ann(move reader)` closes the snapshot and returns an owned
`AnnCache`, copying mapped data before unmapping. `load_ann(cache_path)`
also returns an owned cache. Neither can answer queries until passed to
`sync_ann(move index, move cache)`, which consumes both inputs.

A full sync scans physical rows, decodes live frames and compares stable
IDs and BLAKE3 digests of the selected model's binary64 coordinates. On
a digest match it also checks the graph's scaled coordinates or byte
codes and the inverse norm. Unrelated indexes can have the same generation.
Only new or changed vectors need graph upserts.
Deletes, missing embeddings and model changes remove old entries.
Retired slots retain IDs and coordinates for traversal until reuse or
pruning. Compaction of the typed index alone preserves the live vectors.
Serial sync reuses the saved ID and digest tables. It needs one byte per
old slot to track matches, plus a list of row addresses for new and
changed vectors. Canonical projected F64 frames and projected I8 frames
with a quantized graph share scratch buffers across rows. The digest
always covers decoded binary64 values, including for I8 data. Other
layouts and very small I8 scales use the ordinary decoder.
Changing graph options requires a new build.

`save_ann` atomically replaces a separate file chosen by the caller. Keep
it outside the index and protect it like the source data. The 1 GiB limit
covers the versioned ID and digest table, graph frame and BLAKE3 trailer.
`load_ann` buffers the file in memory. An unchanged mapped save publishes
the verified bytes directly. Other saves stream IDs and graph nodes
through a reusable buffer, flushing at record boundaries with a 256 KiB
target and updating both checksums as they go. Checksums detect accidental
damage; use only trusted caches. Saving runs independently of index
commits. A failed save can leave the old cache or, on `Uncertain`, a
published replacement. Either needs sync on load.

### Open large sidecars with a scheduler

`open_ann_parallel(root, cache_path, checkpoint)` accepts the same optional
receipt and returns the same `Ann` as `open_ann`. It also needs
`std.tasks.Tasks`. Provide the pool in `main` or reuse the caller's
scheduler. This program opens the files from the [CLI example](#try-the-cli):

```blood
namespace example

pub fn main() fails { tallyho.Error } {
    provide { std.sys.Host, std.tasks.PoolTasks } {
        let reader = tallyho.open_ann_parallel("demo", "demo.ann")?
        defer tallyho.close_ann(move reader)
        let count = tallyho.ann_count(reader)
        std.sys.Stdio.eprintln("$count vectors")
    }
}
```

The example prints `2 vectors`. In a helper, declare
`needs { std.sys.Fs, std.tasks.Tasks }` and leave the providers in
`main`. Keep the reader across requests.

The CLI uses this opener for saved graphs. A scheduler width of one
(`BLOOD_THREADS=1` with native `PoolTasks`) or a sidecar under 16 MiB
uses the serial path. An application can always use `open_ann` directly.
For a large graph, the [parallel opener](../../tallyho/vectors/ann_parallel.blood)
validates it while opening the pinned snapshot. It uses up to 12 workers
per batch to decode segments and, for plausible receipts, compute segment
hashes. This batching requires 4–1,024 segments and at least 1 MiB across
the newest two. The caller retains the maps and checks results in snapshot
order. A bad sidecar still takes precedence over an index error.

Without a matching receipt, the opener can also check projected vectors
in parallel. This requires at least four segments, 32,768 live documents
and one old slot per live document. Workers return matching slot numbers
and addresses of edits. The caller checks slot uniqueness and applies
replacements in the same order as serial sync. Masks, missing vectors,
mixed models or validation errors can require a serial scan. A single
late replacement in an otherwise eligible snapshot keeps the completed
checks. See [measurements and memory costs](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/ann-014.md).

### Reuse a verified pair

If the application can retain trusted metadata between processes, it
can request a receipt when saving the graph and pass it to the next
mapped open:

```blood
let receipt = tallyho.save_ann_checkpoint(cache_path, reader)?
// Keep receipt in application state after the save succeeds.
let reopened = tallyho.open_ann(root, cache_path, .Some(move receipt))?
defer tallyho.close_ann(move reopened)
let reused = tallyho.ann_reused(reopened)
```

`AnnCheckpoint` supports JSON. Keep it separate from the graph and
index. **Only supply a receipt from a successful save of a trusted
pair.** The checksum provides no authentication. Never accept a receipt
from an untrusted client or pick one up automatically beside a cache.
The CLI always runs ordinary synchronization.

`save_ann_checkpoint` requires a disk snapshot with segment frames
and writes the same THA v1 bytes as `save_ann`. `open_ann` and
`sync_mapped_ann` still validate the graph. They compare the receipt
against the verified trailer, generation, guards, schema, analyzer,
payload, longest ID bound and ordered BLAKE3 digests of the **complete**
segment frames, including frames inside `CURRENT` and packs. Matching
still reads those bytes. It avoids per-vector
decoding and comparison and reports all live vectors as reused.
A missing or mismatched receipt takes the full sync path. If decoding
the receipt fails, omit it. A damaged graph still fails validation.

For a missing, damaged or unsupported cache, build from the typed snapshot
and save again. A failed build or sync closes the supplied index; reopen
it before retrying. Malformed live frames or inconsistent dimensions for
the selected model require fixing the source documents. Other models
and missing embeddings are skipped. The exact APIs work without a cache.

See the [standalone graph](hnsw.md) for construction settings and
[benchmark results](../benchmarks/methods/ann.md) for the cost of filtering,
quantization and exact reranking.
