# Tallyho 0.10 retrieval protocol

The primary question is whether a reader gets the right document or
answer **first**. Search quality and the ability to decline an
unanswerable question are separate outcomes. Keep the existing reciprocal
rank fusion (RRF) defaults. Evaluate these alternatives before recommending
one for a particular workload.

This protocol fixes the inputs, ranking rules and primary comparisons
before the first scoring of the evaluation sets. It permits input validation,
duplicate checks, label review, export and offline embedding beforehand.
Use any findings from evaluation to plan a later experiment.

## Inputs

- **Development:** Cranfield, SciFact, NFCorpus development and the
  previously studied fictional notes and exchanges (including their
  previously reported test examples). Remove from NFCorpus development
  the question repeated verbatim in its test set. That leaves 323 questions.
- **Public evaluation:** BEIR NFCorpus test (323) and ArguAna (1,406).
  Exclude the query ID in *both* retrieval branches for ArguAna. Five
  judged targets are missing from the archive. Run the 1,401 reachable
  queries and report both that denominator and all 1,406 with five zeros.
  Use up to the first 256 analyzed lexical terms on ArguAna; embed the
  full question. [The exporter](../../tests/ir.py) pins input digests and
  checks counts and judgments.
- **Notes:** [96 fictional sources](../../tests/recall/notes-blind.json)
  across three isolated scopes, 75 positive questions and 21 negatives.
  Fixture SHA-256: `53ea4521c2ee7f6a19d409e7603b2dca982b6f715597dfed570b2b9c97ee841c`.
- **Conversations:** [20 fictional sources](../../tests/recall/conversations-blind.json),
  122 exchanges, 60 questions with one answering message each. Also
  interleave 64 distractor exchanges per source using the
  [existing length control](../passage-benchmark.md).
  Fixture SHA-256: `5b45a7ea0c1dcc53f1c62271930cd5201109d82fe213260e033ae3fc70679432`.

Independent authors prepared the two fictional evaluations. Separate
reviewers checked the intended answers and negatives. The person or
process developing the ranking rules did not inspect the wording.
Group, split, source and answer labels never select a method or weight.
Scope and the explicit self-exclusion are eligibility rules. The groups
reveal which notes have no answer, so they are for reporting only.
These are small, designed tasks. In nine of ten identifier conversations
the distractor precedes the target; decision answers never occupy the
first two reply positions. The long version reuses the same questions.

## Frozen comparisons

Use the [native recall](../recall-benchmark.md) and
[passage](../passage-benchmark.md) drivers. Run lexical search, the
document-only local LSA fit and exhaustive pretrained cosine. The
pretrained input is the optional EmbeddingGemma 2 270M Intel PTL
checkpoint with the existing search prompts, 768 coordinates, stored
as F32. Use the same input bytes for every method on each fixture.
Graph results, if reported, are secondary: quantized graph, exact
reranking and fixed `ef=200`. All weights below are lexical:vector.

| Name | Rule |
| --- | --- |
| `hybrid` | RRF 1:1, constant 60 (default) |
| `weighted` | RRF 1:2, constant 1 (earlier experiment) |
| `relative` | Within-window min–max score, 1:4. Full contribution for a flat branch. |
| `rrf6` | RRF 1:6, constant 1 |
| `evidence` | Same as `rrf6`, with `Auto` on the question and stored body |
| `lexical_evidence` | Lexical passage search with `Auto`, no vector needed |

The [shared code](../../tallyho/evidence.blood) recognizes a single
distinct, case-sensitive identifier and a fixed English/French cue list.
The [document rule](../../tallyho/preference.blood) can move one eligible
hit to the front. The [passage rule](../../tallyho/passage_choice.blood)
can also change the selected message within a source. Each branch supplies
up to eight leading candidates for a literal check. Time preferences
compare two close matches. Preserve the branch maxima and original
scores, record the promotion reason and score the second citation
separately. Do not use context as a primary answer.

## Measures and controls

1. **Public:** primary comparison `relative` versus `hybrid` on
   per-query mean nDCG@10 with linear gains. Also show Recall@100,
   cosine, LSA and the two other RRF weights. Use branch windows of 100.
2. **Notes:** compare `evidence` to `rrf6`, default RRF and cosine on
   top-one and top-five hits. Report identifiers, both translation
   directions, current decisions, corrections and historical questions
   separately. Report negative returns and transfer the two existing
   cosine gates from the earlier notes' development questions without
   refitting: score strictly above `0.86742982268012` or gap strictly
   above `0.11822813605538607`, evaluated separately. A gap requires
   two hits. Count wrong sources and false returns on negatives.
3. **Conversations:** compare `evidence` to `rrf6` on first answers
   at both lengths. Also compare lexical with and without the preference.
   Report first sources, primary answers, answers with the second citation
   and answers with adjacent context, with a window of 12 sources and
   five returned. Track correct-to-wrong and wrong-to-correct changes.
4. **Controls:** compare shared methods with local 0.9 (`b7e2892`).
   For ArguAna only, adapt the 0.9 input reader, limits and eligibility
   to the identical task. Check rankings, scores, scope, counts and
   metrics independently with [report.py](../../tests/recall/report.py)
   and [passages.py](../../tests/recall/passages.py). Keep input and
   ranking fingerprints. Report ties, losses and skipped runs alongside
   gains. Treat timing on these small retrieval tasks as descriptive.
