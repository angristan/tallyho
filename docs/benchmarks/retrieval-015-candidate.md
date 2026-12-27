# Tallyho 0.15 answer selection candidate

This commit freezes the implementation and comparisons for the
[0.15 protocol](retrieval-015-plan.md). Neither engine has scored
the new questions. Development used the 0.12 and both 0.14 fictional
studies. The new rules are optional. They leave the default query
builder, fusion weights, `Auto` and `Expanded` available.

## Comparisons

Use static x86-64 Linux, generic CPU, Blood 0.0.23, `--release --opt 3
--lto off` for the matched historical builds. Repeat with the proposed
Blood 0.0.25 pin in an offline VM. Keep a second 0.14 build on Blood
0.0.24 as a compiler control. Use the same [pretrained setup](retrieval-012-candidate.md)
as before, including title handling. The encoder runs separately.
Neither the engine nor fast-resume needs it.

For each row, use all four suffixes: `lexical`, `lsa`, `sketch 2048`
and `768 F32`. A blank prefix means just the suffix.

| Versions | `--recall` prefix | `--passages` prefix | Purpose |
| --- | --- | --- | --- |
| 0.14 and 0.15 | blank | blank | Original clauses and `Auto` |
| 0.14 and 0.15 | `questions` | `questions` | Existing question clauses and `Expanded` |
| 0.15 | `auto` | use the blank run | Matched lexical fallback for notes |
| 0.15 | `types` | `types` | Original clauses and `AnswerType` |

Run every note scope in its own process. Split the encoded data in
lexicographic scope order, retaining the original document and query
order, scope tags and other fields. Pool counts by question. Run each
conversation length separately. Use the original `--passages export`
and `export-long` inputs, with 64 extra exchanges per source drawn
from the [same filler](../../tests/recall/memory.json).

The primary note comparison is 0.14 `768 F32` against 0.15
`types 768 F32`, using the native `evidence` winner and `Show`
decision. Compare both with 0.15 `auto 768 F32`. The original lexical
run has no answer check. Use 0.15 `auto` as the matched reference
for `types` on lexical and fitted models. Both assess lexical pages
when a query has no projection. Count missing decisions as abstentions.
For conversations use `evidence` for each vector method and
`lexical_evidence` for lexical. Compare each `types` run to the same
suffix with no prefix. Retain the full group counts, both translation
directions and paired changes specified in the protocol, including losses.

Use the [0.14 windows and weights](retrieval-014-candidate.md#rules-and-limits):
100 hits per branch on notes and 12 sources per branch on conversations;
return five sources with one adjacent passage on either side and a
separate second citation. Use exhaustive vectors. Report the default
RRF control (constant 60, equal weights) separately from the evidence
run (constant 1, lexical:vector 1:6). Fit local models independently
from documents in the relevant input only. Ignore judgments, groups,
answer languages and positions throughout ranking and assessment.

## Candidate

- [Notes](../../tallyho/answer.blood). Keep the original `Auto` document
  order. Prepare stricter [value checks](../../tallyho/note_value.blood)
  after ranking. Distinguish dates, clocks, names and measurements.
  Accept a standalone count with a paraphrased noun when the question
  has no code. Check for numeric date fragments, units and rates.
  An exact code in a longer description still needs topical support.
  These are limited English and French cues, not a semantic verifier.
- Preserve the existing status, code, missing-text and minimum cosine
  checks. The default floor is 0.72. For a first-ranked cosine winner
  at least one full gap above the floor, halve the usual required gap:
  at least 0.015 at a score of 0.75 or higher, otherwise 0.03.
  A lone vector cannot establish a gap. The existing direct evidence
  exceptions remain. Lexical and locally fitted models use the term
  policy, with no pretrained cosine thresholds.
- [Conversations](../../tallyho/passage_choice.blood). Keep the order and
  scores of sources. After existing preferences, consider the winning
  branch's second match in the first eight eligible results. With no
  code in the question, a request for a quantity or identifier can
  favor a complete value in an assistant reply when the first reply
  lacks one. Require equal status quality and value support under the
  original plan. Stay within 0.08 cosine or at least 80% of the leading
  lexical score. A swap keeps the original match as the second citation.
- Check the [note reports](../../tests/recall/report.py), including
  pretrained coordinates, and [conversation reports](../../tests/recall/passages.py).
  Rebuild exact pretrained passage scores with the [independent replay](../../tests/recall/passage_scores.py)
  and the corresponding CLI for lexical scores. Check source order,
  assistant roles, score bands, fallback and counts. Keep recognition
  of the requested value in Blood. Compare individual rows across
  compilers after removing timing fields.

This change targets decisions and citation choice. A change to general
document ranking would also trigger the protocol's public controls.

## Inputs

SHA-256 of the full encoded JSON (including timing fields) and the
concatenated little-endian F32 coordinates in document then query order.
Re-encoding can change timings.

| Input | Encoded JSON | Coordinates |
| --- | --- | --- |
| Notes | `0332e0c9d8aea61cc59a5a4850eba232aeca644b241977b5fd8a63f7cb40e12c` | `0fed791ad850186276621dc48e0cf6eac882a5e7b8fc15ea5c50aa1e0c625eba` |
| Conversations | `5290551ce5df862e9417fc0738ea7c79cd42c84f8434132408800220fc300f54` | `2ceb387d74749dfa3b7a1f9ebe2cab49c590decd0c2c682b3783b4d59d07f9d7` |
| Longer conversations | `8cadc26ab5b4bf01ad0e238b2e935427fe7562eb8b6176d52823d463b6fe9c0c` | `44aa796a1c9c48c626d21c3296b62ff234cf0ae602fd4862c688887e0758473d` |
