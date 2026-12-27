# Tallyho 0.15 retrieval protocol

Can an application show more reliable answers while preserving the number
of correct answers it returns? A decision to abstain leaves ranked results
available for browsing.

## Before scoring

The baseline is local 0.14 `df4366517ea5b1d8dc9555c6354b2e3d7e224dd4`.
Separate authors wrote two fictional collections without seeing the
ranking implementation or earlier fixtures. Independent reviewers checked
each question and its alternatives. The authors clarified ambiguous
questions and supporting text before this freeze.

| Input | Size | SHA-256 |
| --- | --- | --- |
| [Notes](../../tests/recall/notes-015.json) | 112 documents, 128 questions | `c44792f1eeb9e231264c1a94d71e8a2b91191a60b984ecdbd79b69910090afcf` |
| [Conversations](../../tests/recall/conversations-015.json) | 28 sources, 175 exchanges, 112 questions | `c7ee02e66836ccf16cbf351c9702f17e9b6ead89ff711bca2af6f46504c46044` |

Commit the candidate settings, implementation and comparison arms before
running **either version** on these questions. Structural checks, exports
and encoding can precede that commit. Use earlier fictional fixtures and
NFCorpus development for design. Preserve the previous studies and report
any correction made after scoring separately.

Use matched native Blood builds and identical input bytes. Follow the
[0.14 method](retrieval-014-candidate.md) for the frozen reference settings,
[local fitted models](../lsa.md) and optional offline pretrained control.
Keep default reciprocal rank fusion available. Do not rank using labels,
groups, scope names, expected languages, fixture positions or knowledge of
the other scopes. IDs serve only for eligibility, identity and stable ties.
These examples test retrieval and evidence checks. They do not establish
general accuracy on a user's history.

## Measures and decision rule

- **Notes.** Split the encoded input into four isolated processes, each
  with 28 documents and 32 questions. Pool counts over all questions.
  The 80 positives have distinct targets, including 20 translations
  (ten each way). The 32 near negatives lack support; the 16 scope
  negatives have answers elsewhere. Report first and top-five hits,
  correct returns, wrong targets on positives, both kinds of false
  returns, abstentions, and paired gains and losses. Include missing
  projections and skipped checks. Precision is correct divided by shown;
  correct coverage is correct divided by 80. The main pretrained comparison
  uses the original query clauses and 0.14 `Auto` as the reference. Require
  higher precision and at least as many correct returns to claim success.
  Compare model-free choices separately. A tradeoff or a failure to
  improve leaves the existing default in place.
- **Conversations.** Each of seven groups has 16 questions with a
  designated assistant reply. Measure the first source, first answering
  exchange, second citation and adjacent context separately. Repeat with
  [64 extra exchanges per source](../passage-benchmark.md). The length
  control reuses the same 112 judgments. Report paired gains and losses
  at both lengths. Keep pretrained `Auto` unless both lengths preserve
  first replies and at least one improves.
- **Public controls.** For changes that affect general ranking, compare
  nDCG@10, MRR@5 and recall@100 on the [pinned BEIR exports](../../tests/ir.py)
  for NFCorpus, SciFact, ArguAna, FiQA and SciDocs. Preserve the ArguAna
  self-exclusion and the second denominator including five missing targets.
  These familiar collections provide regression checks. They contain no
  judgments about whether to display an answer.

Keep all measured outcomes, including regressions. Use the same questions
for each paired comparison and show results for the two translation
directions. Treat small count differences as descriptive evidence.
