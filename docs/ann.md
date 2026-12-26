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

- **Adaptive reranking:** For `n` live vectors, request the larger of `ef`
  and `floor(sqrt(8 * n))`, capped at `n`. With filters and `n > ef`, sample
  up to 64 evenly spaced graph slots and increase breadth by the fraction
  rejected, up to twice the base, `n` or 10,000, whichever is smallest.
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

Adaptive reranking has two exact paths:

1. If `n > ef` and explicit `allowed_ids` contains at most `ef` distinct
   IDs, score those IDs directly with all other filters, skipping the graph.
2. If the scan stops before examining all live vectors and yields
   fewer than `k` qualifying hits (`window` for hybrid), discard it and
   scan the snapshot with the same filters and score floor. This can cost
   a full exact search. The same retry applies if the graph order would
   exceed the 16 MiB retained-ID budget before shorter winners arrive.
   Exhaustive scoring starts with a fresh heap and the same byte limit.

Fixed and raw kNN can underfill even when enough matches exist. A full
page in any mode can still miss better neighbors. Use `knn` for exhaustive
results and a total. Use separate graphs for security boundaries that
require independent traversal, timing or recall.

`AnnPage.breadth` reports the number requested from the graph, including
before a fallback, and is zero for direct IDs or an empty graph.
`exact_fallback` flags either exact path. `candidates` counts qualifying
hits from the final path before trimming to `k`; it can exceed `ef` after
fallback. Breadth does not measure nodes visited.

`ann_hybrid` uses the same [weighted reciprocal rank fusion](hybrid.md)
and evidence as `hybrid_search`. Put shared filters in `lexical`. Lexical
clauses and nodes apply only to text. A document without a matching vector
can still win on lexical evidence. `HybridPage.candidates` counts the union
of the two windows. Each branch has a 16 MiB budget for retained IDs.
Sync measures the longest live ID, including documents without vectors.
An append can raise this bound but never lowers it, even if the longest
ID disappears. If the bound times `window` fits the budget, the lexical
branch can use `top_k`. Otherwise it scans ranked matches and checks the budget as
each hit enters the heap. Stored-only fields can require a record read
for each eligible candidate.

## Grouped conversation search

For [conversation retrieval](conversations.md#read-the-evidence), an active
`ann_passages` vector branch requires `rerank: true` and
`1 <= k <= ef <= 10000`. Only adaptive reranking can skip traversal
for short explicit allow-lists.
The initial budget counts passages. The target counts distinct sources:
`k` for vector-only search or `window` for hybrid. Scope and shared filters
also apply to refinement, fallback and context.

In **both** adaptive and fixed modes, a partial scan with too few sources
triggers an exact vector scan. If the partial scan meets the target,
Tallyho rescores all eligible vectors in the top `k` or `window` sources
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

The [disk reader checks](writer.md#readers-and-merges) determine how
much of the graph can be reused:

- With an unchanged snapshot, all live vectors count as reused.
- On a verified append, Tallyho checks deletions and decodes embeddings
  only for the final live rows in the new segments. A delete followed by
  a reinsertion across missed commits uses the reinserted document.
  Graph maintenance can still include compaction.
- A full reopen, for example after index compaction, resynchronizes
  against the entire snapshot. Reuse counts as zero even if every
  vector checks out unchanged.

`ann_reused` counts the subset of `ann_changes(reader).unchanged` kept
without decoding. Replacing a document with identical coordinates can
increase `unchanged` without increasing `ann_reused`. A build or full
sync reports zero reused vectors.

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
The reader owns IDs, lookup tables, digests, offsets and inverse norms.
It reads coordinates and links directly from the read-only mapping.

**Never edit or truncate a mapped file in place.** Atomic replacement or
removal leaves existing readers pinned to the original file. Sync and
refresh retain the mapping while vectors stay unchanged, even across a
metadata edit. The first vector upsert or deletion copies coordinates and
links into memory and releases the mapping. `ann_mapped` then stays false
for that reader. `close_ann` releases the snapshot and any mapping.

`detach_ann(move reader)` closes the snapshot and returns an owned
`AnnCache`, copying mapped data before unmapping. `load_ann(cache_path)`
also returns an owned cache. Neither can answer queries until passed to
`sync_ann(move index, move cache)`, which consumes both inputs.

A full sync scans physical rows, decodes live frames and compares
stable IDs and BLAKE3 digests of the
selected model's binary64 coordinates. On a digest match it also checks
the graph's scaled coordinates or byte codes. Even unrelated indexes can
have the same generation. Only new or changed vectors need graph upserts.
Deletes, missing embeddings and model changes remove old entries.
Retired slots retain IDs and coordinates for traversal until graph
compaction. Compaction of the typed index alone preserves the live vectors.
Sync temporarily holds both old and new ID and digest tables.
Rebuild with `build_ann` to change options or discard graph history
after heavy churn.

`save_ann` atomically replaces a separate file chosen by the caller. Keep
it outside the index and protect it like the source data. The 1 GiB limit
covers the versioned ID and digest table, graph frame and BLAKE3 trailer.
`load_ann` and owned saves buffer the file in memory. A mapped save
publishes the verified bytes directly. Checksums detect accidental
damage; use only trusted caches. Saving runs independently of index
commits. A failed save can leave the old cache or, on `Uncertain`, a
published replacement. Either needs sync on load.

For a missing, damaged or unsupported cache, build from the typed snapshot
and save again. A failed build or sync closes the supplied index; reopen
it before retrying. Malformed live frames or inconsistent dimensions for
the selected model require fixing the source documents. Other models
and missing embeddings are skipped. The exact APIs work without a cache.

See the [standalone graph](hnsw.md) for construction settings and
[benchmark results](ann-benchmark.md) for the cost of filtering,
quantization and exact reranking.
