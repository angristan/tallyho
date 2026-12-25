# Search dense embeddings and combine them with text

Supply one dense vector per document field and one for the query. Use the same
model revision and preprocessing for the whole embedding space, including any
distinct document and query prompts the model requires. Tallyho stores the
coordinates, ranks by cosine similarity, and can fuse that ranking with a text
query. These APIs need no model files or network access.
To learn a projection from local examples, see [Train a local text encoder](lsa.md).
For approximate retrieval on the same typed index, see
[HNSW with optional exact reranking](ann.md) and the
[recall and memory comparison](ann-benchmark.md).

## Try the CLI

The small vectors here are synthetic coordinates to illustrate the ranking.
Run these commands against a new index:

```sh
./th commit-vectors demo <<'JSON'
{
  "schema": {"retain_source": true, "fields": [
    {"name":"body","kind":"Text"},
    {"name":"dense","kind":"Bytes","indexed":false,"stored":true,"fast":true}
  ]},
  "documents": [
    {"id":"a","fields":[{"name":"body","value":{"Text":{"value":"kitten"}}}],
     "embeddings":[{"field":"dense","model":"example/v1","values":[0.8,0.6]}]},
    {"id":"b","fields":[{"name":"body","value":{"Text":{"value":"young cat"}}}],
     "embeddings":[{"field":"dense","model":"example/v1","values":[1,0]}]}
  ]
}
JSON

./th knn demo <<'JSON'
{"embedding":{"field":"dense","model":"example/v1","values":[1,0]},"k":1}
JSON

./th hybrid demo <<'JSON'
{"lexical":{"clauses":[{"field":"body","text":"kitten"}]},
 "embedding":{"field":"dense","model":"example/v1","values":[1,0]},"k":2}
JSON
```

`knn` returns `b` with cosine 1 and `total: 2`. Hybrid puts `a` first: its
lexical rank is 1 and its vector rank is 2. At the default weights its score
is `1/61 + 1/62`. Document `b` receives only `1/61`.

`commit-vectors` accepts the same `schema`, `analyzer`, `documents` and
`deletes` as `commit-typed`, with an optional `embeddings` array on each
document. For any field named in `embeddings`, the CLI checks every value
in that batch, including raw `Bytes` frames in `fields`. Invalid frames and
inconsistent dimensions for a field and model fail the batch. Other `Bytes`
fields remain opaque. Repeat the schema on every commit. Each upsert replaces the whole
document. Omitting its embedding removes the previous vector. Set `required`
on the field if every document must have a value.

## Embed text in a caller

Reserve a single-valued, stored `Bytes` field in a typed schema. Have your
encoder return `Vec<f64>` for the input text. Pass its output alongside the
text, then commit with `commit_typed` or stage with `upsert_typed`. For example,
in a Blood caller with a `tallyho` dependency:

```blood
priv fn article(schema: tallyho.Schema, id: str, text: str, values: Vec<f64>)
    -> tallyho.TypedDocument fails { tallyho.Error } {
    let doc = tallyho.TypedDocument { id: id.clone(), fields: [
        tallyho.TypedField { name: "body", value: .Text(text.clone()) }
    ] }
    tallyho.add_embedding(schema, mut doc, tallyho.Embedding {
        field: "dense", model: "example/v1", values: values.clone()
    })?
    move doc
}

priv fn find(index: tallyho.Index, text: str, values: Vec<f64>)
    -> tallyho.HybridPage fails { tallyho.Error } {
    let options = tallyho.ParseOptions { default_fields: ["body"] }
    let query = tallyho.parse_index(index, text, options)?
    tallyho.hybrid_search(index, tallyho.HybridQuery {
        lexical: move query,
        embedding: tallyho.Embedding {
            field: "dense", model: "example/v1", values: values.clone()
        }
    })?
}
```

Call `article` with the result of encoding the document and `find` with the
result of encoding the query. Replace `example/v1` in both with a stable model
identifier. To use vectors alone, call `knn(index, KnnQuery { embedding, k: 10 })`.
`embedding_field(embedding)` constructs a `TypedField` directly;
`decode_embedding(field)` recovers the original `Embedding` from `get_typed`.
`add_embedding` also checks the schema declaration and rejects duplicates.

## Storage and validation

- `indexed: false, stored: true, fast: true` lets the scan read projected
  bytes without opening document records. This uses the existing hex tag
  representation and increases directory size. The complete binary frame must
  fit the projected `Bytes` limit of 32,768 bytes.
- For larger vectors or a smaller directory use `indexed: false, stored: true`
  with `fast: false`. Each eligible record must then be read and decoded.
  `retain_source: true` preserves the full typed input including field order.
  Both approaches preserve `TypedDocument.stored` for the application.
- The frame starts with `THV` and version byte `1`, then length-prefixed UTF-8
  field and model names, a dimension count, and little-endian binary64 values.
  Lengths and counts use unsigned `bind` varints. No manifest or segment
  format changes are needed. Source, embeddings and deletes share a generation.
  An open reader stays pinned across commits and compaction until reloaded.
- Names are limited to 1,024 bytes each. A model ID must contain a non-space
  character. Supply 1–16,384 finite coordinates and a nonzero norm. The
  stored values preserve the original bits. Cosine scales both inputs before
  squaring and clamps rounding error to `[-1,1]`.
- The schema describes `Bytes`; it carries no model or dimension registry.
  Missing vectors and other model IDs are skipped. A dimension mismatch
  for the selected field and model on any eligible row fails the query with
  `Invalid`. Use a new model ID for a change of dimension. Generic typed
  writes can supply arbitrary bytes; reserve the field for embeddings.
  A malformed frame or a copied frame with the wrong field name fails with
  `Corrupt`; an unknown frame version fails with `Unsupported`.

## Ranking and filters

`KnnQuery` takes `embedding`, `k` (default 10), and optional `tags`, `ranges`
and `allowed_ids` using `Query` semantics. For example, `"tags":[{"name":"lang",
"value":"en"}],"ranges":[{"name":"year","low":2020,"high":2025}]` requires
both an indexed language tag and a year in the inclusive range. An empty
`allowed_ids` admits no rows. Filtering and live-row checks precede decoding.
The exact scan visits all eligible rows and retains at most `k` winners.
`Page.total` counts all eligible embeddings in the requested space.

`HybridQuery` takes `embedding` and a `lexical` query. Put shared `tags`,
`ranges` and `allowed_ids` **inside `lexical`**. Both branches apply them
before selecting winners. Clauses and nodes restrict only the lexical branch;
do not rely on a lexical clause to enforce access restrictions. An empty
lexical query has normal match-all semantics. Hybrid replaces `lexical.limit`
with `window` and rejects nonzero offset, explicit sort and tie-break fields.

| Option | Default | Meaning |
| --- | ---: | --- |
| `k` | 10 | Number returned, 1 through `window` (up to 10,000 for `knn`) |
| `window` | 100 | Candidates per branch, maximum 10,000 |
| `rank_constant` | 60 | Integer from 1 through 1,000,000 |
| `lexical_weight`, `vector_weight` | 1 each | Finite nonnegative weights; at least one must be positive |

Each enabled branch contributes `weight / (rank_constant + rank)` for an ID
in its window, starting at rank 1. Zero weight disables that branch; both
inputs still require valid declarations. A contribution that underflows to
zero is rejected. Scores sum across branches. Ties use ascending stable ID.
Each branch has a 16 MiB budget for retained IDs.

`HybridPage.candidates` counts unique IDs across the two windows before
trimming. Each hit includes its fused score and `lexical` and `vector`
evidence (`rank`, raw `score`, `contribution`), or `null` for an absent
branch. The vector window can include zero and negative cosines; they still receive
a positive contribution by rank. Candidates below both cutoffs cannot win. Increase `window` to admit
more candidates; fusion holds at most twice that many IDs.
