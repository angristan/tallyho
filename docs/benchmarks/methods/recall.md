# Replay judged queries with lexical or vector search

`bench-th --recall` builds a disposable typed index, reopens and verifies
it, runs the queries and writes one JSON report. Search, fusion and
metrics run in Blood. Start with lexical search and a locally trained
encoder. Pretrained runs also need document and query vectors.
See [answer decisions](../retrieval-016.md#short-notes) and
[public ranking checks](../public-016.md) for 0.16, and the
[earlier measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/recall.md) for comparisons of
[coordinate formats](../../retrieval/hybrid.md#coordinate-precision).
Use the [passage benchmark](passages.md) to compare a single
vector per conversation with one per exchange.

## Run a fixture

Use the [benchmark workspace](search.md#prepare-the-workspace) with
Blood 0.0.25 and the matching standard library. Start a fresh Bash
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

The [synthetic bilingual fixture](../../../tests/recall/memory.json) contains
fictional notes and messages. `scope` restricts both search branches.
The source type, parent ID, query group, split and judgments are
evaluation metadata. Only title and body enter each document embedding.
LSA fits one shared projection over the corpus; use separate indexes
and encoders for independent security domains.

For [Cranfield and SciFact](../../results/relevance.md#check-two-public-collections),
[BEIR NFCorpus](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/nfcorpus.zip),
[ArguAna](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/arguana.zip),
[FiQA and SciDocs](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-012-plan.md#freeze-and-inputs)
and [CQADupStack](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/cqadupstack.zip),
set `data` to a directory containing the [pinned archives](../../../tests/ir.py). `--export`
checks hashes, record counts and judgments, then creates a new file.
If the Cranfield download is gzip-compressed, decompress it to the
specified plain tar before checking the pinned hash.

```bash
python3 -ISB tests/ir.py cranfield "$data/cran.tar.gz" --export "$work/cranfield.json"
python3 -ISB tests/ir.py scifact "$data/scifact.zip" --export "$work/scifact.json"
python3 -ISB tests/ir.py nfcorpus-dev "$data/nfcorpus.zip" --export "$work/nfcorpus-dev.json"
python3 -ISB tests/ir.py nfcorpus "$data/nfcorpus.zip" --export "$work/nfcorpus.json"
python3 -ISB tests/ir.py arguana "$data/arguana.zip" --export "$work/arguana.json"
python3 -ISB tests/ir.py fiqa "$data/fiqa.zip" --export "$work/fiqa.json"
python3 -ISB tests/ir.py scidocs "$data/scidocs.zip" --export "$work/scidocs.json"
for forum in android webmasters; do
  python3 -ISB tests/ir.py "cqadupstack-$forum" "$data/cqadupstack.zip" \
    --export "$work/cqadupstack-$forum.json"
done
```

NFCorpus development drops the question duplicated in test. ArguAna
requires `--recall`: remove the question's own ID in both branches
and use the first 256 analyzed lexical terms. Keep the entire query
for the encoder. The archive lacks the sole target of five questions.
For a full-set mean multiply the reachable mean by 1,401 / 1,406.
See the [evaluation plan](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-010-plan.md) for the
independently authored [bilingual notes](../../../tests/recall/notes-blind.json).
For [the 0.12 evaluation](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-012-plan.md), use
[`notes-012.json`](../../../tests/recall/notes-012.json) with 80 positive
questions and 48 negatives across four scopes.
The [first 0.14 study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014-plan.md), its
[confirmation](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014-confirm.md) and the
[0.15 study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-015-plan.md) use the same
counts on separate fixtures. Use [isolated scopes](#compare-question-plans-and-isolated-scopes)
for each.
The [0.16 notes](../../../tests/recall/notes-016.json) contain 96 positives,
40 questions with a nearby but unsupported answer and 24 whose answers
are outside the selected scope. Keep all four scopes separate.

Use `--recall` for FiQA, SciDocs and both CQADupStack forums.
For each forum `ir.py` checks the three ZIP members individually:
the corpus, questions and test judgments. Use each forum as a separate
index. The two forums cover only part of CQADupStack.
Keep all documents, including FiQA's 38 blank
texts. One has a positive judgment. FiQA reuses numbers in separate
query and document ID spaces, so leave self exclusion off.

Two historical session comparisons used synthetic fixtures with application
query plans, timestamps, tags and ID masks. Their exporter is on an unpublished
fast-resume branch. Skip these two comparisons when reproducing the study
from this repository. The public collections and fictional fixtures work
independently of fast-resume.

## Use pretrained vectors

Choose any one fixture above as `input` and use a fresh `work`
directory for each replay. The optional
[local encoder bridge](../../../tests/recall/encode.py) requires a working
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
            256-I8-200 512-I8-200 768-I8-200 768-F32-200; do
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

### Compare question plans and isolated scopes

Use `--recall questions lexical` to measure
[question clauses and lexical answer decisions](../../retrieval/hybrid.md#search-short-notes-without-a-vector).
The `questions` prefix also accepts `lsa`, `sketch 2048` or a vector
configuration such as `768 F32`. It selects `Expanded` evidence. Omit
the prefix for the original BM25 clauses and `Auto` evidence. The
[sketch](../../retrieval/lsa.md#try-a-lexical-sketch) takes a width
from 64 through 4,096 and stores I8 vectors. Both local models fit the
same document sample. The report flags `questions` and `term_answers`.
With a missing projection the `questions` replay also runs lexical
evidence and assessment. `report.py` checks lexical scores within each
query plan and exact vector order across plans.

Use `--recall auto lexical` and `--recall types lexical` to compare
`Auto` and `AnswerType` on the same BM25 pages. Both prefixes keep the
original clauses. Both also accept `lsa`, `sketch 2048` or `768 F32`
and assess a lexical fallback if a projection is missing. These
reports set `lexical_fallback`; `types` also sets `answer_type`.
Use an unprefixed run to reproduce the original behavior.

For the [0.16 comparison](../retrieval-016-candidate.md#runs),
compare 0.15's `--recall auto lexical` with 0.16's
`--recall support lexical`. Give each build the same compact UTF-8
input per scope, with a final newline. Score the `evidence` ranking
and check the first hit when the decision is `Show`. Record missing
decisions and skipped checks separately. The new mode selects
[support clauses and `Support` evidence](../../retrieval/hybrid.md#check-for-local-support).
It sets `questions`, `support`, `assess_answers` and `term_answers` to true.
The `support` prefix also accepts `lsa`, `sketch 2048` or, outside the
0.16 comparison, `768 F32`.
Like `questions`, it assesses the lexical fallback when a projection
is missing, even though `lexical_fallback` is false. Compare rank and
answer decisions separately: this prefix changes both stages.

A `scope` filter limits eligible hits. For fully separate statistics
and local models, partition the input first. This earlier 0.14/0.15
example uses encoded notes, Python 3.12+ and both benchmark binaries:

```bash
i=0
while IFS= read -r part; do
  i=$((i + 1))
  input="$work/scope-$i.json"
  printf '%s' "$part" > "$input"
  reports=()
  for version in old new; do
    bin=./bench-014
    forms=(lexical lsa sketch-2048 768-F32
           questions-lexical questions-lsa questions-sketch-2048 questions-768-F32)
    if [[ $version == new ]]; then
      bin=./bench-th
      forms+=({auto,types}-{lexical,lsa,sketch-2048,768-F32})
    fi
    for form in "${forms[@]}"; do
      IFS=- read -ra args <<< "$form"
      out="$work/scope-$i-$version-$form.json"
      "$bin" --recall "${args[@]}" < "$input" > "$out"
      reports+=("$out")
    done
  done
  python3 -ISB tests/recall/report.py --check-cosine "$input" "${reports[@]}" \
    > "$work/summary-$i.json"
done < <(jq -c '. as $d | [.queries[].scope] | unique[] as $s |
  $d | .documents |= map(select(.scope == $s)) |
  .queries |= map(select(.scope == $s))' "$work/encoded.json")
```

Keep per-question IDs for paired counts. Sum correct, returned and
positive counts before computing precision and coverage across scopes.
A missing assessment counts as abstention. Plain `lexical` has no
answer policy.

## JSON contract

Each document needs `id`, `title` and `body`; each query needs `id`,
`text` and `judgments`. A judgment is `{"id":"a","grade":1}`. Use
grades 0–255 and at least one positive grade for an answerable query.
An empty list denotes a question with no answer. If using `scope`,
provide a nonempty scope on every document and query. The default text
field is `title + "\n" + body`; the lexical query is a disjunction
of 1–256 analyzed terms. An optional `term_limit` from 1 to 256 keeps
only that many leading terms; absent or zero rejects longer queries.
`exclude_self: true` removes the query ID before either branch ranks.
Omit both options for a custom application replay. Supply `batch` and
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

Limits: 448 MiB of JSON, 1–60,000 documents, 1–2,048 queries, 1–4,096
input dimensions, 128 bytes per ID and 8,192 bytes per query.
The complete projected frame must fit 32,768 bytes; for example, 4,096
binary64 coordinates already consume that budget before the header.
Normal indexing, query and LSA training limits still apply. Exit code
2 indicates bad options; 1 indicates an input, execution or output error.

## Interpret the report

- The native report retains IDs, branch scores, fusion orders, the
  protected-first order, wall times and the SHA-256 of the entire input.
  `index_bytes` counts segment files and `CURRENT`. `graph_bytes` here
  counts the entire optional `.ann` sidecar. In the separate
  [compact scale benchmark](ann.md), the corresponding field
  is `ann.sidecar_bytes`.
- `hybrid` uses equal weights and RRF constant 60. `weighted` and
  `rrf6` use constant 1 and lexical:vector weights 1:2 and 1:6.
  `relative` normalizes each branch separately at 1:4. `evidence` adds
  [automatic preferences](../../retrieval/hybrid.md#prefer-a-code-or-decision) to `rrf6`.
  A blank application question or an inspected field above 65,536 bytes
  keeps the `rrf6` order and records `evidence_skipped`. The verifier
  counts these cases and excludes them from evidence timing.
- `assess_answers: true` marks vector runs and lexical runs with a
  `questions`, `auto`, `types` or `support` prefix. The native report includes an
  [answer decision](../../retrieval/hybrid.md#decide-whether-to-show-an-answer)
  for projected queries and for lexical checks under those prefixes,
  unless the evidence check was skipped.
  `runs[i].answers` in the verifier output compares showing every
  `evidence` winner with following the native decision. Vector runs
  include three more rules: first in both branches and each of the
  two [transferred cutoffs](#replay-the-transferred-cutoffs) separately.
  The native rule abstains when a
  check was skipped or an unprefixed query lacked a projection.
  For a missing projection with any of the four prefixes, it assesses
  the lexical fallback with `search_notes`. The `always` rule shows any available
  winner, including a fallback.
  Precision is `null` when the rule shows nothing. Runs follow command-line
  order. Plain `lexical` has no `answers` field; `questions lexical` does.
  Evaluate false returns on a set with negatives.
- Native means cover all positive topics. The verifier rechecks those
  means and reports `quality` for the test split when present. A
  development-only run reports `split: "dev"`. `hit1`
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
  timestamp and ID tie ordering, RRF and relative contributions and the
  protected-first and identifier policies. When given matching exact
  and ANN reports it also computes neighbor overlap. `fixture_sha256`
  hashes canonical JSON with sorted keys, compact separators and UTF-8.
  `vectors_sha256` includes the model, dimensions and vectors, excluding
  run-specific encoder timings. `input_sha256` includes those timings
  and the exact input whitespace. `ranking_sha256` covers ordered query
  rows excluding timings and `answer`. Compare the decisions separately.
  Each report can use the current method set or the complete original
  0.9 set.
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
  serialization. The timed methods run in order: lexical, vector,
  default RRF, weighted RRF, relative, `rrf6`, then `evidence`.
  The verifier counts timed samples, includes measured zeros and
  reports skipped LSA projections separately. Percentiles use nearest
  rank across queries. The bridge records warm query inference
  separately. Use repeated, interleaved runs on an idle host before
  drawing conclusions from small timing differences.

## Compare inputs across runs

The [0.10 data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-010.json) identify the exact replay
bytes with `input_sha256`. A fresh run of the encoder changes that
digest because the JSON includes timings. For a comparison independent
of those times, hash the **unencoded** fixture and the **ordered vectors**
separately. For the latter, keep just `id` and `vector` on each row,
documents first and then questions. Run this with the original `input`
and its encoded copy. For a [passage replay](passages.md),
set `name` to the fixture name (for example `conversations-blind-long`)
and use the two paths shown in the comment instead.

```bash
encoded="$work/encoded.json"
# For conversations: input="$work/$name.json"; encoded="$work/$name-encoded.json"
python3 -ISB - "$input" "$encoded" <<'PY'
import hashlib, json, pathlib, sys
fixture, encoded = (json.loads(pathlib.Path(p).read_bytes()) for p in sys.argv[1:])
def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()
print("fixture_sha256", digest(fixture))
print("ordered_vector_sha256", digest([
    {"id": row["id"], "vector": row["vector"]}
    for kind in ("documents", "queries") for row in encoded[kind]
]))
PY
```

Look under `fixture_sha256` and `input_check.ordered_vector_sha256`
on the five evaluation inputs or NFCorpus development (`dev-split`).
Continue using the **same encoded file** for every report in one replay.

## Replay the transferred cutoffs

The [0.10 notes](../../../tests/recall/notes-blind.json) have no development
split. For this fixture `report.py` does not fit thresholds. To reproduce
the [abstention results](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-010.md#bilingual-notes-and-unanswered-questions),
use the exact F32 report for these notes and the two earlier thresholds.
This `jq` command counts each rule separately and reports how many
negative questions both accepted. A positive with the wrong first source and
an unanswered question are separate errors.

```bash
jq --slurpfile input "$work/encoded.json" '
  [ .queries | to_entries[] | .value as $r | $input[0].queries[.key] as $q
    | if $q.id != $r.id then error("question order") else $r.vector end
    | {score: (length > 0 and .[0].score > 0.86742982268012),
       gap: (length > 1 and (.[0].score - .[1].score) > 0.11822813605538607),
       outcome: (.[0].id as $id
         | if ($q.judgments | length) == 0 then $q.group
           elif any($q.judgments[]; .id == $id and .grade > 0) then "correct"
           else "wrong" end)} ]
  | def counts: group_by(.outcome) | map({key: .[0].outcome, value: length}) | from_entries;
    {score: (map(select(.score)) | counts), gap: (map(select(.gap)) | counts),
     both: (map(select(.score and .gap)) | counts)}
' "$work/run-768-F32.json"
```
