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
Both query commands load and synchronize in memory without saving.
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

For [grouped conversation search](conversations.md#read-the-evidence),
`ann_passages` rescores selected conversations and can fall back to an
exact scan. The limits below describe `ann_knn` and `ann_hybrid`.

`AnnSearch.ef` defaults to 100. It sets both the graph search breadth and
the number of candidates requested. Choose `k <= ef <= 10000` for `ann_knn`
or `k <= window <= ef <= 10000` for hybrid with an enabled vector branch.
`rerank` defaults to true: Tallyho recomputes exact cosine from the
[stored coordinates](hybrid.md#coordinate-precision) for eligible candidates,
then selects the best scores with ascending ID as the tie-break.
Set it to false to use graph scores, which
may reflect quantization. Both modes check the live document and model.

Set `query.min_cosine` to require an inclusive minimum on the score
used for ranking. With reranking this is the recomputed cosine; with
`rerank: false` it is the graph score. The threshold does not affect
traversal. It can remove vector evidence from a hybrid hit while
leaving its lexical contribution intact.

The graph can visit documents outside the filters. Before ranking, the
adapter resolves each returned ID in the pinned snapshot and applies
`tags`, `tag_filters`, `ranges` and `allowed_ids` just as [exact kNN](hybrid.md#ranking-and-filters)
does. `AnnPage.candidates` counts eligible
candidates meeting the minimum before trimming to `k`. Selective filters
can leave fewer than `k` hits even when more matches exist. Increase
`ef` for recall or use
`knn` for exhaustive results and a total. Reranking cannot recover omitted
neighbors. Use separate graphs for security boundaries that require
independent traversal, timing or recall.

`ann_hybrid` uses the same [weighted reciprocal rank fusion](hybrid.md)
and evidence as `hybrid_search`. Put shared filters in `lexical`. Lexical
clauses and nodes apply only to text. A document without a matching vector
can still win on lexical evidence. `HybridPage.candidates` counts the union
of the two windows. Each branch has a 16 MiB budget for retained IDs.
Sync measures the longest live ID, including documents without vectors.
An append can raise this bound but never lowers it, even if the longest
ID disappears. If the bound times `window` fits the budget, the lexical
branch can use `top_k`. Otherwise it scans ranked matches and checks the budget as
each hit enters the heap. The vector adapter resolves at most `ef`
IDs per request, plus query planning and graph traversal. Stored-only
fields can require a record read for each eligible candidate.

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
- A full reopen, for example after index compaction, runs `sync_ann`
  against the entire snapshot. Reuse counts as zero even if every
  vector checks out unchanged.

`ann_reused` counts the subset of `ann_changes(reader).unchanged` kept
without decoding. Replacing a document with identical coordinates can
increase `unchanged` without increasing `ann_reused`. A build or full
sync reports zero reused vectors.

To release the snapshot and keep the graph, call `detach_ann(move reader)`.
Pass the returned cache to `sync_ann` with a newly opened index. To resume
from a saved cache:

```blood
let cache = tallyho.load_ann(cache_path)?
let reader = tallyho.sync_ann(tallyho.open_index(root)?, move cache)?
defer tallyho.close_ann(move reader)
```

A detached cache cannot answer queries. A full sync scans physical rows,
decodes live frames and compares stable IDs and BLAKE3 digests of the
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
Loading and saving buffer the file in memory. Checksums detect accidental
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
