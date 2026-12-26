# Replay judged queries with pretrained embeddings

`bench-th --recall` builds a disposable typed index, reopens and verifies
it, runs the queries and writes one JSON report. Search, fusion and
metrics run in Blood. Start with lexical search and a locally trained
encoder. Pretrained runs also need document and query vectors.
See the [measured results](benchmarks/recall.md) and
[coordinate formats](hybrid.md#coordinate-precision).
Use the [passage benchmark](passage-benchmark.md) to compare a single
vector per conversation with one per exchange.

## Run a fixture

Use the [benchmark workspace](benchmark.md#prepare-the-workspace) with
Blood 0.0.23 and the matching standard library. Start a fresh Bash
shell in the disposable checkout containing `bench-th`. Exit it after
the last replay to remove the working files. The verifier
uses only Python's standard library (3.12+ for `--check-cosine`). Keep
inputs, embeddings and full rankings in a private directory. They can
contain source text and IDs.

```bash
set -euo pipefail
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
input=tests/recall/memory.json
./bench-th --recall lexical < "$input" > "$work/lexical.json"
./bench-th --recall lsa < "$input" > "$work/lsa.json"
python3 -ISB tests/recall/report.py "$input" "$work/"{lexical,lsa}.json
```

The [synthetic bilingual fixture](../tests/recall/memory.json) contains
fictional notes and messages. `scope` restricts both search branches.
The source type, parent ID, query group, split and judgments are
evaluation metadata. Only title and body enter each document embedding.
LSA fits one shared projection over the corpus; use separate indexes
and encoders for independent security domains.

For the [two public collections](relevance.md#check-two-public-collections),
set `data` to a directory containing the pinned archives. `--export`
checks hashes, record counts and judgments, then creates a new file.
If the Cranfield download is gzip-compressed, decompress it to the
specified plain tar before checking the pinned hash.

```bash
python3 -ISB tests/ir.py cranfield "$data/cran.tar.gz" --export "$work/cranfield.json"
python3 -ISB tests/ir.py scifact "$data/scifact.zip" --export "$work/scifact.json"
```

The two session collections come from fast-resume's separate `blood`
branch. Its `blood/docs/hybrid-study.md` explains how to export the
synthetic `FR_RECALL_JSON=1` and `FR_RECALL_JSON=challenge` fixtures.
They include application query plans, timestamps, tags and ID masks.
The engine repository has no fast-resume build dependency.

## Use pretrained vectors

Choose any one fixture above as `input` and use a fresh `work`
directory for each replay. The optional
[local encoder bridge](../tests/recall/encode.py) requires a working
LiteRT-LM 0.20.1 Python environment, the Intel PTL NPU checkpoint and
its OpenVINO dispatch library directory. The script checks the model
digest before inference. Supply your own trusted runtime and model;
the benchmark never downloads them. Set `python`, `model` and `dispatch`
to absolute paths. For the single-title session control, append
`--single-title` after `"$dispatch"`.

```bash
"$python" -BsP tests/recall/encode.py "$model" "$dispatch" \
  < "$input" > "$work/encoded.json"
```

The same native replay accepts vectors from another encoder in the
format below. Give each model, prompt convention and preprocessing
revision its own ID. Use prefixes only with models trained for that
use. All the following runs read **the same bytes**, including the
lexical and LSA controls, so one verifier invocation can check them.

```bash
reports=()
for form in lexical lsa 768-F64 768-F32 768-I8 512-I8 256-F32 256-I8 128-I8 \
            256-I8-200 512-I8-200 768-I8-200; do
  IFS=- read -ra args <<< "$form"
  out="$work/run-$form.json"
  ./bench-th --recall "${args[@]}" < "$work/encoded.json" > "$out"
  reports+=("$out")
done
python3 -ISB tests/recall/report.py --check-cosine "$work/encoded.json" "${reports[@]}" \
  > "$work/summary.json"
```

For example, `--recall 512 I8` searches exactly. `--recall 512 I8 200`
builds a quantized HNSW graph and reranks with fixed `ef=200`
(`adaptive: false`). Graphs use
12 neighbors and construction breadth 80. The last argument must be
100–10,000 because each branch requests 100 hits. `--recall lsa`
uses the default local model and fits at most 2,048 evenly spaced
documents in input order. A missing projection yields no dense hits;
the fused order then falls back to the lexical branch with ID ties.

## JSON contract

Each document needs `id`, `title` and `body`; each query needs `id`,
`text` and `judgments`. A judgment is `{"id":"a","grade":1}`. Use
grades 0–255 and at least one positive grade for an answerable query.
An empty list denotes a question with no answer. If using `scope`,
provide a nonempty scope on every document and query. The default text
field is `title + "\n" + body`; the lexical query is a disjunction
of analyzed terms. For a custom application replay supply `batch` and
`queries[].lexical` together. The batch must contain the same IDs in
order and two text fields per document (title followed by body).
The first row supplies the field declarations. Omit `scope` for this
mode. Application filters belong in `tags`, `ranges` and `allowed_ids`.
Use zero offset and no explicit sort. A numeric `tie_break` is allowed:
the benchmark replays both the original and ID-tied lexical order and
uses the latter for fusion.

For pretrained runs set `model` (nonblank, up to 256 bytes) and
`dimensions` on the collection. Set `vector` on **each** document
and query. Use hex for little-endian binary32, eight hex digits
per coordinate. For example, `[1, 0]` becomes `0000803f00000000`.
The native reader checks the entire input vector for finite values,
keeps the requested prefix on both sides and appends `/d<N>` to the
model ID. Every retained prefix must have a nonzero norm. Storage
precision affects documents. Query vectors remain unquantized and
cosine normalizes both sides.

Limits: 96 MiB of JSON, 1–10,000 documents, 1–512 queries, 1–4,096
input dimensions, 128 bytes per ID and 4,096 bytes per query.
The complete projected frame must fit 32,768 bytes; for example, 4,096
binary64 coordinates already consume that budget before the header.
Normal indexing, query and LSA training limits still apply. Exit code
2 indicates bad options; 1 indicates an input, execution or output error.

## Interpret the report

- The native report retains IDs, scores, both fusion orders, the
  protected-first order, wall times and the SHA-256 of the entire input.
  `index_bytes` counts segment files and `CURRENT`. `graph_bytes` here
  counts the entire optional `.ann` sidecar. In the separate
  [compact scale benchmark](ann-benchmark.md), the corresponding field
  is `ann.sidecar_bytes`.
- Native means cover all positive topics. The verifier rechecks those
  means and reports `quality` for the test split when present. `hit1`
  and `hit5` count topics with at least one positive by that rank.
  `mrr5` gives misses zero. `ndcg10` uses linear gains; `recall100`
  averages the fraction of relevant documents found for each topic.
  Group arrays give Hit@1, Hit@2 and Hit@5 counts. No-answer queries
  are excluded from these quality scores. They still contribute to
  timings, graph comparisons and the abstention study.
- To test automatic recall, assign `split: "dev"` or `split: "test"`
  to every query. `automatic` reports results on the test set for
  unconditional retrieval, lexical and vector agreement, a strict
  cosine cutoff and a strict gap between the first two cosines. The
  latter two use the maximum development score on wrong hits. A `null`
  rule means no such error was available to calibrate it.
- The verifier checks IDs, scopes, filters, duplicate suppression,
  timestamp and ID tie ordering, both RRF calculations and the
  protected-first and identifier policies. When given matching exact
  and ANN reports it also computes neighbor overlap. `fixture_sha256`
  hashes canonical JSON with sorted keys, compact separators and UTF-8.
  `vectors_sha256` includes the model, dimensions and vectors, excluding
  run-specific encoder timings. `input_sha256` includes those timings
  and the exact input whitespace.
- `--check-cosine` independently reconstructs stored values from the
  supplied binary32 inputs. It uses `math.hypot` and `math.sumprod` to
  compute every eligible cosine for exact search and each returned
  cosine for reranked ANN. It checks score errors below `1e-12` and
  reports any rankings that agree only within that tolerance under
  `audit.near_ties`. Omit the flag for faster verification. Check the
  development cutoff examples with
  `python3 -ISB -m doctest tests/recall/report.py`.
- Timing starts immediately before each search on a reused reader.
  It excludes parsing, projection, JSON, ANN construction and result
  serialization. Order is lexical, vector, standard RRF, weighted RRF.
  The verifier counts timed samples, includes measured zeros and
  reports skipped LSA projections separately. Percentiles use nearest
  rank across queries. The bridge records warm query inference
  separately. Use repeated, interleaved runs on an idle host before
  drawing conclusions from small timing differences.
