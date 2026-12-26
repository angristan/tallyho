# Tallyho 0.14 retrieval protocol

Measure three things separately: the first relevant result, the first
answering exchange, and which answers an application could show without
sending the reader to a list. A search result remains available for
browsing after abstention. Preserve the existing default fusion.

## Two freezes

1. Commit this plan with new fictional questions **before scoring them**.
   Separate authors and reviewers prepared the two sets. The reviewers
   edited wording for clarity before the freeze. Keep the questions and
   judgments out of development. Use earlier fixtures and the NFCorpus
   development split to design and test changes. All published 0.12
   measurements count as development evidence here.
2. Commit the candidate rules, weights, limits and comparisons before
   measuring either engine on these two sets. Export, structural checks
   and offline encoding may precede the second freeze. Record any later
   correction and its effect. Report unfavorable results. Use the same
   input bytes, benchmark options and CPU baseline for matched runs.

Compare with local 0.13 `13a6a3186fe4f81411dcbeeca5042f897ab67de8`.
Use native Blood for indexing, embedding with the local model,
ranking, answer checks and passage selection. Keep the optional
[offline encoder](../../tests/recall/encode.py) separate from the
engine. Use the [0.12 configuration](retrieval-012-candidate.md)
for pretrained controls. No real histories enter this comparison.

## Inputs

- [Notes](../../tests/recall/notes-014.json): 112 documents, 28 per
  scope. Search only within the requested scope. Of 128 questions, 80
  have one target. The other 48 either request an unsupported fact
  related to the topic (32) or a fact supplied only elsewhere (16).
  The positives include 20 cross-language questions, 12 corrections,
  12 decisions, 12 quantities, 8 historical questions, 8 paraphrases
  and 8 identifiers.
- [Conversations](../../tests/recall/conversations-014.json): 28
  sources, 171 exchanges and 112 questions, each targeting one assistant
  reply. There are 16 questions per group, including eight in each
  direction of translation. Repeat with the existing
  [64 extra exchanges per source](../passage-benchmark.md).
  The length control adds no independent judgments.

SHA-256 in that order:

```
2b94507f695e5b0a2c8b072732345dcb2e7e91432077bbb83d66c93eee485de5
de3eb52f8762cee98ac6dd2cae1e653f1631067a7802005c5bdc5bd9b275958e
```

Use the complete pinned [BEIR test splits](../../tests/ir.py) for
NFCorpus, SciFact, ArguAna, FiQA and SciDocs as public regression
checks. Retain the five missing ArguAna targets in a second denominator
and exclude self matches there. These are familiar datasets.
Do not interpret them as new blind tests or as answerability judgments.

## Measures

- **Notes:** Report first and top-five accuracy on the 80 positives.
  For each answer policy, count correct returns, wrong targets on
  answerable questions, both types of false return and abstentions.
  Precision is correct divided by shown. Coverage here is correct
  divided by 80. Count absent projections or skipped checks in the
  denominator; record any lexical fallback. Show the cross-language
  counts and paired gains and losses. Aim to improve precision without
  reducing correct returns. Report a tradeoff if only one improves.
- **Conversations:** Count first-source hits and first answering
  exchanges out of 112 at each length. Count a second citation and
  adjacent context separately. Keep filters and source grouping intact.
- **Public data:** Report nDCG@10, reciprocal rank and recall at the
  measured cutoff on judged queries. Compare BM25, document-only LSA,
  fusion and the proposed model-free choices. Keep earlier controls
  visible if the new choices hurt general retrieval.

Use all available questions, including ties. No group, source ID,
judgment, fixture position, expected language or out-of-scope text can
be a ranking feature. IDs serve only identity, deterministic ties and
eligibility. Do not equate heuristic agreement with factual correctness.
