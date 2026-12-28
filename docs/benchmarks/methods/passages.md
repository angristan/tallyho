# Measure retrieval inside conversations

The [passage search API](../../retrieval/conversations.md) returns a conversation and
the exchange that matched. The first benchmark asks how often each is
correct. The second measures the cost and recall of grouped search as
the index grows. Both use a native Blood executable and disposable
indexes. See the [0.16 citation results](../retrieval-016.md#conversation-citations),
[earlier passage study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/passages.md) and
[retained graph measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/portable.md#refreshing-one-exchange).

## Replay questions with known answers

Build `bench-th` as in [Prepare the workspace](search.md#prepare-the-workspace).
Run the examples from the root of that disposable checkout, with a
private temporary directory. All eight fixtures are fictional:

| Input | Conversations | Exchanges | Questions |
| --- | ---: | ---: | ---: |
| [Development](../../../tests/recall/passages.json) | 12 | 104 | 24 |
| [Earlier evaluation](../../../tests/recall/passages-heldout.json) | 8 | 64 | 16 |
| [0.10 evaluation](../../../tests/recall/conversations-blind.json) | 20 | 122 | 60 |
| [0.12 evaluation](../../../tests/recall/conversations-012.json) | 24 | 167 | 96 |
| [0.14 evaluation](../../../tests/recall/conversations-014.json) | 28 | 171 | 112 |
| [0.14 confirmation](../../../tests/recall/conversations-014-confirm.json) | 28 | 182 | 112 |
| [0.15 evaluation](../../../tests/recall/conversations-015.json) | 28 | 175 | 112 |
| [0.16 evaluation](../../../tests/recall/conversations-016.json) | 35 | 243 | 140 |

Each question identifies one source and one complete assistant reply.
The first two fixtures cover identifiers, paraphrases, French–English
retrieval and decisions. The [0.10](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-010-plan.md)
and [0.12](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-012-plan.md) studies each reserved a fresh
fixture for evaluation. The long version interleaves
64 extra exchanges per source. It preserves the original questions,
replies and relative order. The extra exchanges come from the same
[81 fictional notes](../../../tests/recall/memory.json) for all eight fixtures.
They are distinct within each conversation and recur across sources.
This isolates the effect of extra material. Count each question once
when reporting the number of independent judgments.

Start a fresh Bash shell for these runs. Exit it after your last replay
to remove the working files. Start with lexical and local LSA runs:

```bash
set -euo pipefail
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
for set in passages passages-heldout conversations-blind conversations-012 \
           conversations-014 conversations-014-confirm conversations-015 conversations-016; do
  input="tests/recall/$set.json"
  ./bench-th --passages export < "$input" > "$work/$set.json"
  ./bench-th --passages export-long tests/recall/memory.json \
    < "$input" > "$work/$set-long.json"
  for name in "$set" "$set-long"; do
    for mode in lexical lsa; do
      ./bench-th --passages "$mode" < "$work/$name.json" > "$work/$name-$mode.json"
    done
  done
done
```

For the pretrained runs, keep the same shell and working directory.
Use the [optional offline encoder](recall.md#use-pretrained-vectors)
with your own trusted runtime, model and dispatch directory. Set
`python`, `model` and `dispatch` as described there. The engine
itself has no model or inference runtime dependency.

```bash
for name in {passages,passages-heldout,conversations-blind,conversations-012}{,-long} \
            {conversations-014,conversations-014-confirm,conversations-015}{,-long}; do
  encoded="$work/$name-encoded.json"
  "$python" -BsP tests/recall/encode.py "$model" "$dispatch" \
    < "$work/$name.json" > "$encoded"
  for form in lexical lsa 768-F64 768-F32 768-I8 512-I8 256-I8 512-I8-100 512-I8-500 768-F32-200; do
    IFS=- read -ra args <<< "$form"
    ./bench-th --passages "${args[@]}" < "$encoded" > "$work/$name-$form.json"
  done
  python3 -ISB tests/recall/passages.py "$encoded" \
    "$work/$name-"{lexical,lsa,768-F32,768-F32-200}.json > "$work/$name-summary.json"
done
```

The arguments select a coordinate prefix (1–4,096), the storage
precision and optionally fixed HNSW breadth `ef` (100–10,000) with
exact reranking (`adaptive: false`). Omit `ef` for exhaustive cosine.
For every run, both index
layouts receive the same question vectors. The optional encoder sees
an empty title, a newline and the document body after its document
prefix. Prefix truncation happens after inference. Query coordinates
stay unquantized. The LSA baseline fits one model on up to 2,048
evenly spaced passage texts from the current corpus, then uses it for
both layouts. It never trains on the questions.

For the [0.16 comparison](../retrieval-016-candidate.md#runs),
generate both exports with 0.15. Compare its `--passages lexical` with
0.16's `--passages support lexical` on each export. Score the
`lexical_evidence` method under `passage` at each length. Count a
recovery via a second citation or adjacent context separately from a
first-reply hit. The `support` prefix also accepts `lsa`, `sketch 2048`
or, outside this comparison, `768 F32`. It selects
[support clauses](../../retrieval/hybrid.md#check-for-local-support) and
[`Support` citation selection](../../retrieval/conversations.md#read-the-evidence).
Reports set `questions`, `expanded` and `support` to true. Check first
source and first reply separately: the clauses can change source rank
even when only the citation carries `promoted: "Support"`.

For [0.15](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-015-candidate.md), repeat each run with
`types` before the mode. For example, `--passages types lexical` keeps
the original query clauses and asks for `AnswerType` evidence. The
report sets `answer_type` and records `promoted: "AnswerType"` when
that choice changes a citation.

For the [0.14 confirmation](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014-confirm.md),
repeat the runs with `questions` before the mode. This enables question
clauses and `Expanded` evidence. Use `--passages expanded 768 F32` or
`--passages expanded lexical` to change only the evidence policy. The
report records both choices as `questions` and `expanded`. Omitting the
prefix uses the original clauses and `Auto`. To reproduce the earlier
[0.14 comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014-candidate.md), use its
frozen revision: it expanded evidence even without the prefix.

Use `--passages questions sketch 2048` for the lexical sketch.
The local encoders fit on passages alone and use that one space for
both layouts. The verifier counts absent
query projections as `missing_projections` once per question. It checks
that the vector page is empty and that every other affected method
returns the corresponding lexical page, including any preference.

### Input contract

`export` reads `scope`, ordered `sources` and `queries`. A source
contains `id` and `messages` in the [passage input format](../../retrieval/conversations.md#split-at-message-boundaries).
Each question has a unique `id`, `text`, `group`, `source` and `message`.
Use at most 4,096 bytes and 1–256 analyzed terms per question.
`message` must name an assistant reply contained in one passage. A
fragment of a longer answer would be ambiguous. `export-long` requires
1–64 alternating user/assistant pairs per source and at most 100
sources. It validates the original judgment before adding distractors.

The export contains whole conversations first, followed by passages in
source and ordinal order. Each whole body joins the message texts with
one newline. One body can use at most 65,536 bytes. The two layouts use
the same schema, with one synthetic `whole` message per conversation
for the whole-document control. Inputs may contain up to 5,000 sources,
10,000 documents across both layouts and 512 questions. A replay reads
at most 96 MiB of JSON and builds one [writer batch](../../indexing/writer.md) per
layout. Writer limits can be reached first.

An alternative encoder can fill in `model`, `dimensions` and each
document and query `vector` using the [recall format](recall.md#json-contract).
Keep the export and its encoded copy together. The driver regenerates
the document order and text and checks the vector representation.
Only the caller can establish that a vector came from the specified
model and exact text. Re-encode after edits and record input digests.

### Read the report

- `whole` and `passage` report document count, index bytes (segments
  plus `CURRENT`), commit, open and graph construction time. `graph_bytes`
  measures the separate quantized sidecar. Commit includes planning,
  checking the encoder input order, frame encoding and publication.
- Each method returns at most five distinct sources, with a branch
  window of 12. `lexical` uses the analyzed question terms as optional
  `body` clauses. `vector` uses cosine. `hybrid` uses equal weights and
  rank constant 60. `weighted` uses lexical weight 1, vector weight 2
  and rank constant 1. `relative`, `rrf6` and `evidence` use the
  [same settings as document retrieval](recall.md#interpret-the-report).
  `lexical_evidence` applies automatic preferences with no vectors.
  Group labels and answer IDs enter evaluation only.
- [The optional verifier](../../../tests/recall/passages.py) aligns the
  exported bodies with the original messages, reconstructs the citations
  and checks grouping, order, promotions and all four measures. Supply
  the exact same input bytes to each run. Current reports include
  `input_sha256`; legacy 0.9 reports lack that check. `ranking_sha256`
  covers the layout, method, query ID and hits in report order.
- `parent` counts the correct conversation in first place and in the
  first five. In `passage`, `answer` also requires the labeled reply
  in that conversation's primary passage. `with_second` adds the next
  best eligible match from the winning branch. `with_context` instead
  adds the immediate neighbors. Each count credits a question at most
  once. A second exchange can reveal the answer without improving the
  primary answer count or changing the conversation's rank.
- Per-question `primary_ns` times retrieval without extra evidence.
  `query_ns` times the response with one neighbor per side and a second
  match when available. The passage benchmark alternates which runs
  first and checks that the primary IDs and scores agree. Whole runs
  use a single measurement for both. Timing excludes encoding, opening,
  graph construction, evaluation and writing the JSON report. A missing
  LSA query projection counts as a vector miss with null timings; the
  hybrid methods can still use the lexical query.
- On graph runs, `graph_candidates` records the size of the deterministic
  candidate pool per query, checked in an untimed replay. Compare it
  with `graph_vectors` to spot exhaustive walks on small indexes. A
  partial pool triggers [refinement](../../retrieval/ann.md#grouped-conversation-search)
  within shortlisted sources if enough sources qualify. Otherwise
  `exact_fallback` is true. Hybrid needs 12 sources, so this always
  happens for a partial pool on the eight-source fixture. Use the larger
  workload below to measure approximation.

For example, inspect the misses on the longer held-out conversations
with `jq`. This joins by input position, checks each question ID and
tests both the source ID and the original message ID:

```bash
jq --slurpfile gold "$work/passages-heldout-long.json" '
  .passage.methods[] | select(.method == "vector") | .queries
  | to_entries[] | .value as $row | $gold[0].queries[.key] as $q
  | if $q.id != $row.id then error("question order") else $row.hits[0] end
  | select(.source != $q.source or (.messages | index($q.message)) == null)
  | {id: $q.id, question: $q.text, expected: [$q.source, $q.message],
     source, messages, second: .second.messages}
' "$work/passages-heldout-long-512-I8.json"
```

To reproduce the exploratory identifier check, find all matches of
`[A-Za-z0-9]+(?:[-_/.][A-Za-z0-9]+)+` in the question. Keep only strings
with both a digit and a letter. If exactly one survives, search the
passage index with that string as the sole `phrase` clause on `body`.
Use `k: 5`, `window: 100` and `context: 0`. Accept the primary hit only
if `candidates == 1` and its text contains the original case-sensitive
string. Otherwise use the 512 I8 cosine result. One candidate means one
conversation; it can still have multiple matching passages.

### Check the source scores

For the [0.12 study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-012.md), we checked the
exhaustive F32 runs against a separate `th` built from 0.11 (`57146fa`).
The [0.10 study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-010.md) used 0.9 (`b7e2892`).
Set `reference` to the path of that trusted executable. Use Python
3.12+ in the same shell as the pretrained replay. Run the command
from the checkout containing the checker. For [0.14](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014.md),
use the 0.14 checker and set `reference` to each measured revision's
own CLI. For 0.15 use the current checker with each build's CLI.
For `support`, `questions`, `types` and `expanded`, use the corresponding report
filename in place of `768-F32.json` and a separate output file.
The benchmark revisions `4cc5c0c` and `77fd193` predate `--reference-th`.

```bash
for name in {passages,passages-heldout,conversations-blind,conversations-012}{,-long} \
            {conversations-014,conversations-014-confirm,conversations-015}{,-long}; do
  python3 -ISB tests/recall/passages.py --reference-th "$reference" \
    "$work/$name-encoded.json" "$work/$name-768-F32.json" \
    > "$work/$name-checked.json"
done
```

The [optional checker](../../../tests/recall/passage_scores.py) builds two
temporary lexical indexes with the reference CLI. It uses
`support-clauses` for `support` runs (use a CLI with that command),
`question-clauses` for `questions` runs and one `raw_term` clause per
analyzed token otherwise. It fetches every matching lexical hit and
groups the hits by source. Independently, it computes all cosines from
the exported binary32 coordinates. Each branch retains up to four
exchanges per source and ranks sources by their best score. The checker
combines the first 12 sources from each branch using the fixed rules.
Equal votes select the vector branch for citations.

`runs[0].oracle` counts source hits checked across both layouts and
all five ranks. The six base methods must agree on source order,
primary ordinal and runner-up. Absolute score errors must be below
`1e-12`. Relative fusion divides by the branch's score range, which
can amplify tiny differences between dot products. The checker uses
`math.sumprod` and `math.hypot` for the independent order. For relative
scores it also replays the scaled, sequential binary64 operations.
The cosines in the retained window must agree within `1e-12`, both
calculations must pick the same five sources in order and the same
citation branches, and the reported scores must match the sequential
replay within `1e-12`. `max_relative_error` records the largest
absolute difference between the two fused calculations at ranks 1–5.

We added this second calculation after scoring the 0.15 fixtures.
Both versions failed the original check on the same long, whole-source
`questions` query (zero-based index 39). Its cosine range was only
0.006616025. For source `9e1b431a`, the relative scores differed by
`1.0445e-12`. The largest raw cosine difference in that run was
`2.45e-15` or less. Replaying the operation order reproduced that
source's score exactly. The change only affects validation. We kept
the original reports, judgments, rankings and decision rules.

For preference runs the checker verifies scores, eligible code matches
and citation changes, including retention of the original winner.
It does not predict which language cues should trigger a promotion.
The check requires the full input width, F32 storage and exact search.

## Measure grouped search at scale

```bash
for trial in 1 2 3; do
  for sources in 2000 5000; do
    ./bench-th --passage-scale "$sources" 100 > "$work/scale-$sources-$trial.json"
  done
done
```

The command accepts 100–5,000 sources and 1–128 queries (defaults:
1,000 and 24). Each source has 16 exchanges and a unique project number
per exchange. The workload generates [clustered vectors](ann.md#workload)
with 256 dimensions on disjoint streams for documents, the edit and
queries. These coordinates have no semantic relation to the text.
The writer stores scaled I8 vectors in batches of 250 conversations.

Each query asks for ten distinct sources and a neighbor on each side.
`exact` and `ann[].probes` include ordered `source:ordinal` pairs and
latency in nanoseconds. Compare each quantized, reranked HNSW run
with the exact top ten. Select by **both** `ef` and `adaptive`: fixed
runs use 100, 500 and 1,000; the adaptive run uses 100. Earlier fixed
results do not measure adaptive search. `fallbacks` counts full scans;
refinement alone leaves `fallback` false. `parents` counts shared
sources at any rank. `passages` additionally requires the same winning
ordinal. The driver verifies citation IDs and neighbor boundaries. An
extra ordinal-zero query at fixed `ef=10` must fall back and reproduce the
filtered exhaustive page, with no neighboring text.

The first 16 probes also measure the common term `ready`, one unique
project number and paired evidence at fixed `ef=500`. `paired_opportunities`
counts all ten slots per probe. `paired_ann_total` counts shared primary
passages. `paired_ann_correct` counts those with a matching runner-up.
Divide by the first denominator for joint recall and the second for
agreement given the right primary. The flat `paired_*_ordinals` arrays
follow each method's own primary order. `paired_fallbacks` counts
searches that needed a full scan.

`update_ns` changes one exchange; `noop_ns` repeats the same source
unchanged. Both open fresh snapshots. The benchmark applies the **same
published edit** to two copies of the original graph. First, `ann_refresh_ns`
measures `refresh_ann` on the reader and graph that just served the queries.
It includes the reader reload. `ann_reused`
counts the vectors carried forward without rereading them. `ann_noop_ns`
repeats the call without intervening writes. Next, `graph_load_ns`,
`reopen_ns`, `graph_sync_ns` and `graph_resave_ns` measure mapping and
verifying the sidecar, opening the index, syncing and saving separately.
Sync materializes the graph because the edit changes a vector. Earlier
runs used `load_ann` before sync. The driver checks that both paths
reached the same generation and validates
the change counts and reuse. Caches may be warm on both paths.

Finally the benchmark opens a retained reader, checks the unchanged
source 16 times (`warm_noop_ns`), restores the original exchange
(`warm_update_ns`) and refreshes the reader (`reader_refresh_ns`).
The update times include synthetic vector generation where required.
They exclude neural inference. The retained refreshes exclude sidecar writes.
