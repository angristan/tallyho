# Tallyho 0.16 model-free retrieval protocol

Can a local search return more correct answers and cite the right reply
more often using only the indexed text? Keep the ranked list available
when the application withholds an answer.

## Freeze before scoring

Compare the local 0.15 baseline
`dda0bc08efd5b9627a820177cd05989bdc81c450` with a candidate frozen
in a separate commit. Two authors independently wrote fictional English
and French material without access to the code, rankings or earlier
fixtures. Independent reviewers checked every target, competing answers,
language and unsupported question. The authors clarified the disputed
items and the reviewers approved both revisions before this freeze.

| Input | Size | SHA-256 |
| --- | --- | --- |
| [Notes](../../tests/recall/notes-016.json) | 144 documents, 160 questions | `2e3a8374a8aa153873145ab44c030ab6938655cdd311c4a78c445e709aae5fb9` |
| [Conversations](../../tests/recall/conversations-016.json) | 35 sources, 243 exchanges, 140 questions | `99b0f1822ef54ef5f1ea2383a9d7067fec7b3c43ab9377db9b90eb6b787d3361` |

Keep the material blind to candidate development. Use earlier fictional
studies and public development data to choose the rules. Commit the
implementation, comparison arms, parameters and scoring procedure
before running **either engine** on this collection. Record any later
corrections separately. Never let judgments, groups, expected language,
positions in the fixture, scope names or target IDs influence ranking,
query expansion or answer selection. Use IDs only for eligibility,
grouping, stable ties and checking results.

Use matched release builds for each comparison. Run the native Blood
benchmark with the same input bytes on both sides. Keep the existing
lexical, locally fitted and fusion controls available. No pretrained
model, external service, query labels or shared history is required.
The primary comparison uses lexical search alone.

## Measures and decisions

- **Notes.** Run each of four scopes in a separate process with its
  original 36 documents and 40 questions. Pool by question. The 96
  positives have distinct targets, including 12 translations in each
  direction. The 40 near negatives have no support. The remaining 24
  negatives have answers outside the selected scope. Report first and
  top-five hits on positives, correct answers shown, answers citing the
  wrong positive target, both classes of false returns and abstentions.
  Precision is correct answers divided by answers shown. Correct
  coverage is correct answers divided by 96. Use the existing lexical
  `Auto` check as the reference for answer decisions. Require at least
  as many correct answers, at least as high precision and a strict
  improvement in one of the two to claim a better answer policy.
- **Conversations.** Each question names one source and one answering
  assistant reply. There are 20 questions in each of seven groups,
  including ten translations in each direction. Measure the first
  source, first answering exchange, separate second citation and
  adjacent context. Repeat after adding [64 exchanges per source](../passage-benchmark.md).
  The length control reuses the same 140 judgments. A better citation
  policy must preserve or improve both first-source and first-reply
  counts at each length and improve first replies at least once.
- **General ranking.** Preserve the reference BM25 and reciprocal rank
  fusion defaults. Check general ranking changes against the five
  [pinned BEIR exports](../../tests/ir.py): NFCorpus, SciFact, ArguAna,
  FiQA and SciDocs. Report nDCG@10, MRR@5 and recall@100, preserving
  ArguAna's self-exclusion and both denominators for its five missing
  targets. The public sets measure relevance only.

Report paired gains and losses, group counts and both translation
directions. Include regressions, missing decisions and skipped checks.
Keep the reference default for any trade-off. Small differences describe
these fictional collections; they do not establish accuracy on real
histories.
