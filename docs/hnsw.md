# Standalone HNSW graph

A graph holds one embedding field, model revision and dimension count. Keep the
graph and the documents it describes at the same application revision. The
graph owns its IDs and coordinates and has no dependency on an open index.
For a graph tied to a typed snapshot, use the [ANN adapter](ann.md).

```blood
let graph = tallyho.new_hnsw(tallyho.HnswOptions {
    field: "dense", model: "example/v1", dimensions: 2
})?
let e = tallyho.Embedding { field: "dense", model: "example/v1", values: [1.0, -0.5] }
tallyho.hnsw_upsert(mut graph, "a", e)?
let hits = tallyho.hnsw_search(graph, e, 10, 64)?
let bytes = tallyho.encode_hnsw(graph)?
let restored = tallyho.decode_hnsw(bytes.view_of())?
```

## Search and tuning

- `neighbors` (M) defaults to 12, range 2–64. Insertion selects up to M
  neighbors on each shared layer, preferring different directions. Reverse
  links replace retired or distant neighbors when full. Layer zero stores up
  to 2M links per node and upper layers store up to M. Two implicit links to
  adjacent slots keep layer zero connected after pruning.
- `ef_construction` defaults to 80, range M–65,536. It controls the number
  of candidates retained during insertion. The diversity pass considers up
  to the nearest 4M of these. Increasing it trades build time for recall.
  Promotion is deterministic by slot, with probability about 1/M per level
  and a maximum of 24 levels. Insertion order affects the graph.
- `hnsw_search` uses fixed breadth `1 <= k <= ef <= 65536`.
  Greedy upper-layer descent seeds a best-first search on layer zero.
  Higher `ef` generally improves recall.
  Results contain up to `k` live IDs, ordered by descending cosine then
  ascending ID among discovered candidates. When `ef` covers the live
  population, the retained set can include every live row. Empty graphs
  return no hits after query validation. A query allocates a frontier,
  up to `ef` retained scores and a visited bit per physical slot, including
  retired slots (rounded up to 64-bit words, at most 125,000 bytes).
  A difficult query can still visit the entire graph.
- Inputs must be finite, nonzero vectors with matching metadata. Dimensions
  range from 1 to 16,384. Field names follow the embedding naming rules;
  field and model are each limited to 1,024 bytes. IDs are nonempty and
  limited to 65,536 bytes. `hnsw_search` checks a total 16 MiB ID budget
  before copying results. Reduce `k` if the IDs exceed it.
- `quantized` defaults to true. Divide each coordinate by the vector's
  maximum absolute coordinate before rounding to the nearest multiple of
  1/127 (half steps away from zero). Store one byte per dimension,
  with zero encoded as 127. Full precision stores the scaled coordinates as
  eight-byte floats. Each node caches its inverse norm. `hnsw_search`
  uses a full-precision query. The [adaptive ANN adapter](ann.md#large-quantized-graphs)
  can use a quantized query to find candidates before exact reranking.
  Scores include negative values and are clamped to [-1, 1].
  Quantization can change ordering even with exhaustive traversal. Keep
  original embeddings separately if exact reranking is required.

## Mutations and storage

`hnsw_upsert` validates before replacing an ID. `hnsw_delete` returns false
for a missing or previously deleted ID. Retired nodes remain traversable
and retain their IDs and coordinates in snapshots. A mutation that retires
at least a quarter of the slots rebuilds synchronously from live rows.
`compact_hnsw(mut graph)` also does this on demand, for example before
exporting a snapshot after deletions. Rebuilding can change approximate
results and temporarily needs space for both graphs. A graph holds up to
1,000,000 slots; insertion compacts at the cap when possible.

`hnsw_count` returns the live count in constant time. `hnsw_options` borrows
the configuration. `hnsw_stats` walks the nodes and reports live and retired
counts, layer count, stored directed links and coordinate payload bytes
including retired slots. For 100,000 128D vectors the coordinate payload is
12,800,000 bytes quantized or 102,400,000 bytes full precision. Budget
additional memory for IDs, the lookup table, links, cached scores and
allocation overhead.

The `THG` version 1 frame stores options, slot count and nodes in insertion
order, followed by little-endian CRC32 over the preceding bytes. Each node
contains a length-prefixed UTF-8 ID, live flag, fixed-width coordinates and
per-layer lists of slot numbers. Counts, lengths and references use unsigned
varints. Full precision uses little-endian f64 bits. Layer counts derive from
the slot and M. Loading checks version, checksum, bounds, live ID uniqueness,
coordinate range and normalization, link targets, duplicate and self links,
and exact frame consumption. `decode_hnsw` owns the decoded data and
rebuilds the lookup table and inverse norms without reinserting nodes.
Insertion computes missing link scores on demand when choosing a neighbor
to evict. The [mapped ANN reader](ann.md#open-a-saved-cache) validates the
same frame but reads coordinates and links from its pinned sidecar.
CRC32 detects accidental damage; authenticate snapshots separately
if they cross a trust boundary.

The frame limit is 512 MiB. A separate 1 GiB accounting limit charges nodes,
IDs, coordinates, layers and links on both write and read. These limits can
prevent serializing a large in-memory graph. Encoding and decoding each
require memory for the graph and the contiguous frame.

## Scale checks

The [large-window test](../tallyho/hnsw_tests.blood) builds 12,000
deterministic 128D rows, reloads the graph and requests 10,000 hits
with `ef = 10000`. The [ANN benchmark](ann-benchmark.md) measures recall
against exact cosine on 48D data through 100,000 documents, including
updates, deletions and filtered searches. A [384D study](benchmarks/ann-09.md)
compares adaptive and fixed search up to a million slots. Tune on
representative data: recall at a given search breadth varies with the
distribution.
