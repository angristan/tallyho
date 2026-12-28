# Train a local text encoder

Use `train-model` when your corpus contains terms that occur in similar
contexts. The resulting [latent semantic analysis](../../tallyho/vectors/lsa.blood)
(LSA) model maps short texts to dense vectors. It runs in Blood on the
CPU. It learns associations only from the examples you supply. For a
pretrained encoder, use [external embeddings](hybrid.md) instead.

## Try it

Run from a workspace containing `./th`. The training texts teach two
topics. None of the three indexed documents contains the word `bicycle`.

```sh
(
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
model="$tmp/topics.thl"
index="$tmp/index"

./th train-model "$model" <<'JSON'
{"documents":[
  "bike pedals road commute", "bicycle pedals road commute",
  "cycling pedals road commute", "cyclist pedals road commute",
  "boat harbor ocean tide", "ship harbor ocean tide",
  "ferry harbor ocean tide", "sailing harbor ocean tide"
],"options":{"dimensions":2,"iterations":24}}
JSON
./th model-info "$model"
echo '{"text":"bicycle"}' | ./th encode-text "$model"

./th commit-text "$index" "$model" <<'JSON'
{"batch":{"schema":{"fields":[
  {"name":"body","kind":"Text"},
  {"name":"dense","kind":"Bytes","indexed":false,"stored":true,"fast":true}
]},"documents":[
  {"id":"a","fields":[{"name":"body","value":{"Text":{"value":"cycling"}}}]},
  {"id":"b","fields":[{"name":"body","value":{"Text":{"value":"sailing"}}}]},
  {"id":"c","fields":[{"name":"body","value":{"Text":{"value":"skateboard"}}}]}
]}}
JSON
echo '{"text":"bicycle","k":1}' | ./th search-text "$index" "$model"
echo '{"text":"skateboard"}' | ./th search-text "$index" "$model"
echo '{"text":"skateboard","lexical_weight":0}' | ./th search-text "$index" "$model"
)
```

Training reports 14 terms and two dimensions. `commit-text` reports two
embeddings. `bicycle` returns `a` through the vector branch. `skateboard`
is outside the fitted vocabulary and returns `c` through the lexical
branch. Disabling lexical ranking for that query returns an empty page.

## Check the retrieval paths

The [native fixture](../../tests/semantic_tests.blood) trains on 40 synthetic
sentences about eight topics. Every sentence shares the word `guide`.
Two labels and three query words per topic appear separately in similar
contexts. The eight indexed documents each contain two labels and a
new identifier. The query words never appear in the index.

| First result matches the intended document | Lexical only | Cosine only | Hybrid |
| --- | ---: | ---: | ---: |
| Known query word absent from every document | 0/24 | 24/24 | 24/24 |
| Identifier absent from training | 8/8 | 0/8 | 8/8 |

Eight mixed queries also ranked the expected document first in both
branches. The fixture checks serialization before querying. These are
controlled examples of learned context and lexical fallback. They do
not predict relevance on an unrelated corpus. Evaluate with your own
held-out queries before replacing a lexical ranking.

In a disposable copy of the [benchmark workspace](../benchmarks/methods/search.md#prepare-the-workspace):

```sh
cp tests/semantic_tests.blood tallyho/
blood test tallyho/semantic_tests.blood --engine native --release
```

## Index and query

- `train-model MODEL` takes `documents` and optional `options`. It atomically
  replaces the named model file. Keep this file outside the index. Use
  a fresh path for each revision so readers can keep using the old one.
- `model-info MODEL` reports the fingerprint, term count and actual
  dimensions. `encode-text MODEL` takes `text` and optional `field`. It
  returns an `Embedding` or `null` if there is no usable projection.
- `commit-text INDEX MODEL` takes a [typed batch](../fields/typed-index.md) in
  `batch`, with optional `source` (default `body`) and `field` (default
  `dense`). Each document needs one `Text` value at `source` and no value
  at `field`. Reserve a stored, single-valued `Bytes` field for vectors.
  An unencodable document keeps its original fields; a required vector
  field rejects such a batch. All document changes share one publication.
- `search-text INDEX MODEL` takes `text`, `source`, `field` and the
  [fusion options](hybrid.md#ranking-and-filters). The lexical branch
  parses `text` with `source` as its default field and a 65,536-byte
  parser limit. Provide a separate
  `lexical` query for filters or to keep literal input out of the parser.
  Put shared restrictions in `lexical.tags`, `lexical.ranges` or
  `lexical.allowed_ids`. A lexical clause restricts only that branch.
  Set `lexical_weight: 0` for vector-only retrieval. `min_cosine` filters
  vector matches before fusion. The bound is validated even for a query
  with no usable projection. Cosine search visits
  every eligible live document; `k` and `window` bound the retained hits.
  Set `fusion: "Relative"` for within-window normalization. Optional
  `evidence: "Auto"` (or `"Literal"`, `"Current"`, `"Earlier"`, `"Expanded"`,
  `"AnswerType"`, `"Support"`) uses `text` and the stored `source` field for the
  [identifier and decision checks](hybrid.md#prefer-a-code-or-decision).
  To [assess the leading document](hybrid.md#decide-whether-to-show-an-answer),
  also set `answer`, for example `answer: {}`. With `evidence: "Support"`,
  pass [support clauses](hybrid.md#check-for-local-support) separately
  in `lexical.clauses` if you want the pair boosts. When the query has
  no projection, set `answer: {basis: "Terms"}` to assess the lexical
  fallback. With the default basis a lexical winner then gets `NoVector`.

In Blood, call `train_text_model(documents, options)`, then
`embed_batch(model, move batch, source, field)` to obtain a new typed batch
and the number of embedded documents. Commit with `commit_typed`.
`add_document_embedding` modifies one document for use with a buffered
writer. These helpers skip unusable projections. The typed commit enforces
required vector fields. `embed_text` produces an optional vector and `search_text` returns
a `HybridPage`. `model_info` and `model_analyzer` inspect the encoder.

## What training computes

Each distinct surviving term gets an IDF of
`1 + ln((1 + documents) / (1 + document_frequency))`. Its row weight is
`(1 + ln(frequency)) * idf`. Training normalizes nonempty rows to unit
length and applies power iteration to the implicit term covariance matrix.
Two orthogonalization passes remove previous directions. Disconnected
groups of terms share no documents, so each fitted axis stays in one
group. A weak, discarded group cannot become a perfect neighbor through
normalization of a small residual.

`dimensions` defaults to 16, `iterations` to 8, `min_documents` to 1,
and `analyzer` to the [default analyzer](../analysis/analysis.md). Iteration is
approximate. Near-tied directions can be sensitive to training order and
rounding. The actual rank can be smaller than requested. The same fitted
analyzer and weights project both queries and documents. The encoder
discards unknown words and returns no coordinates for a projection with
norm at most `1e-12`. A small training vocabulary or a poorly chosen
rank can miss relevant results. Evaluate on representative held-out queries.

| Bound | Limit |
| --- | ---: |
| Training documents, vocabulary entries, documents per `embed_batch` | 65,536 each |
| Input bytes per source text / bytes per vocabulary spelling | 262,144 / 1,024 |
| Training text plus unique term bytes / batch source text | 16 MiB each |
| Token candidates per text / across a fit or batch | 262,144 / 1,048,576 |
| Cumulative filter work, including discarded candidates where charged | 16,777,216 units |
| Dimensions / iterations | 128 / 64 |
| Dense basis cells / estimated solver work | 2,097,152 / 1,000,000,000 units |
| Encoded analyzer / generated vector frames per batch / model file | 1 MiB / 16 MiB / 32 MiB |

Analyzer-specific limits also apply. The solver checks the requested
rank after clamping it to the matrix shape. It can reject a large
combination of individually valid parameters before iteration.

## Reuse and compatibility

`save_text_model` and `load_text_model` work on files. `encode_text_model`
and `decode_text_model` work on the same bytes. The [v1 format](../../tallyho/vectors/model.blood)
starts with `THL` and version byte 1. It stores the canonical analyzer JSON,
vocabulary size, rank, ordered vocabulary with IDF, and the basis in axis
order. Strings and counts use unsigned `bind` varints; weights are
little-endian binary64. The final 32 bytes are a BLAKE3 digest of the body.
The model ID is `lsa-v1:` followed by the hexadecimal digest. The digest
identifies the projection and detects accidental damage. It provides no
proof of origin. The file contains vocabulary and analyzer data; protect
it like the index.

Keep the exact model used to encode the documents. Training and index
publication are separate operations. A different fingerprint makes
older embeddings invisible to the vector branch; lexical search continues
to work. Re-encode the corpus before switching models. The loader checks
the digest, bounds, vocabulary, finite weights, unit norms and pairwise
orthogonality. Unknown versions fail with `Unsupported`.

## Try a lexical sketch

To use local vectors without training an LSA projection, fit a
[`SketchModel`](../../tallyho/vectors/sketch.blood) on a sample of documents.
Use the same model for documents and queries. It needs no external
encoder. It measures shared stems and prefixes; unrelated words can
collide and translations may share no features. Pass the training texts
as `examples: Vec<str>`. Declare `dense` as a stored, single-valued
[`Bytes` field](hybrid.md#try-the-cli) in `schema`.

```blood
let model = tallyho.fit_sketch(examples, tallyho.SketchOptions {})?
let info = tallyho.sketch_info(model)
if tallyho.embed_sketch(model, "dense", text)? is .Some(vector) {
    tallyho.add_embedding_as(schema, mut doc, vector, .I8)?
}
```

The width defaults to 2,048 and accepts 64–4,096. Use `info.model` and
`info.dimensions` to identify the vector space. `info.terms` counts
stems with a dedicated coordinate. Keep the sample to refit on reopen:
there is no sketch file format. Check the resulting ID before reusing
stored vectors. With a different ID, regenerate all vectors in that
space. Empty projections return `.None`; keep a lexical query available.

The fitter accepts 1–2,048 documents of up to 256 KiB each, 16 MiB
total, 1,048,576 candidate words and 65,536 distinct stems. It folds
accents, drops common English and French words, and applies the English
Snowball stemmer. Tokens longer than 128 bytes are skipped. The most
frequent stems get at most three quarters of the coordinates; two
signed hashes place other stems and four-byte prefixes in the remainder.
An encoded text is also limited to 256 KiB. See [answer assessment](hybrid.md#decide-whether-to-show-an-answer)
for why lexical support matters with this model. Compare
[fictional notes and conversations](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014.md) and
[public document retrieval](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/public-014.md) before choosing
between lexical queries, sketches and LSA.
