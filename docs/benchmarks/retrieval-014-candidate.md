# Tallyho 0.14 retrieval candidate

This is the second freeze in the [protocol](retrieval-014-plan.md).
The 240 new questions are still unscored. The rules below apply to
both conversation lengths. Do not select weights or methods from the
new results. Development used earlier fictional sets and NFCorpus
development. The public test collections and the 0.13 controls on them
are familiar regression checks.

## Matched comparisons

Use the same static x86-64 Linux, generic CPU, Blood 0.0.23 release
configuration (`--opt 3 --lto off`) for the historical comparison.
Cross-check the pinned 0.0.24 build separately. Use the
[0.12 pretrained setup](retrieval-012-candidate.md), including title
handling and prompts, for the fictional inputs. Neither version ranks
using labels. Compare native `--recall` reports for notes and native
`--passages` reports for whole conversations and their exchanges.

| Arm | Notes | Conversations |
| --- | --- | --- |
| 0.13 | `lexical`, `lsa`, `768 F32` | same |
| 0.14, unchanged clauses | `lexical`, `lsa`, `768 F32` | same |
| 0.14, `questions` prefix | `lexical`, `lsa`, `sketch 2048`, `768 F32` | same |

- Split the encoded notes **by scope before running either version**.
  Each process receives only one scope's documents and queries in input
  order, including the scope tags. Use exactly the same bytes across
  methods. Pool counts across scopes by question, never average percentages.
  An eligibility filter by itself would still share BM25 statistics and
  locally fitted models. Each conversation fixture already has one scope.
- For notes compare 0.13 pretrained evidence with `questions 768 F32`
  for both ranking and answer decisions. Compare local LSA with the new
  lexical and sketch choices. Show the unchanged-clause arm separately.
  The original `lexical` benchmark reports ranking only. The new
  `questions lexical` arm also runs `search_notes` and assesses answers.
  Compare native `Show` against the [previous controls](../../tests/recall/report.py)
  on the same pretrained evidence winner: always return it if present,
  require both branches to agree with it, require a top cosine strictly
  above 0.86742982268012 or require a top-two cosine gap strictly above
  0.11822813605538607. Include skipped rows in these controls.
- For conversations the primary comparison keeps the original query
  clauses and uses pretrained evidence. This isolates citation selection.
  Compare lexical evidence with both query builders. Development first
  answers on the 96 earlier questions were 45 → 46 with original clauses
  and 42 with `questions`; the longer control gave 41 → 43 and 40.
  Keep both results even if they disagree. Report the first answer, then
  the additional opportunities from a second match or adjacent context.
- On the five public exports compare both versions with `lexical` and
  `lsa`, plus 0.14 `questions lexical`, `questions lsa` and
  `questions sketch 2048`. Include vector-only, default fusion and
  evidence results. Use the full lexical budgets in the exports,
  including the explicit ArguAna truncation and self-exclusion. No
  pretrained inference or answerability judgments on these controls.
  Report nDCG@10, MRR@5 and recall@100. For ArguAna use 1,401 exported
  queries and repeat the means over 1,406 with five zero contributions.

SHA-256 of the static binaries used for this freeze:

| Version | Benchmark | CLI for score replay |
| --- | --- | --- |
| 0.13 | `792380a066d44e48a06b8bba771f7c7fca564b46f38a0d30966add9bb63b1003` | `489c22c5da04fbafa5d8c57342b2d3f143a682a2691896a5ae0ebbf8af8ea6e5` |
| 0.14 | `05b33763fe5b77a28b678ef6f686c041a109b7ad7db3d598c01c15f2c3e7b74f` | `e6fd821e8d3826238151cf2d2e72616710416a823c665e69a24ef7507db6c086` |

## Rules and limits

Keep the [fusion settings](retrieval-012-candidate.md#what-to-compare):
RRF 1:1 with constant 60 (default), relative 1:4, RRF 1:2 and 1:6
with constant 1, plus the 1:6 run with automatic evidence selection.
Weights are lexical:vector. Use exhaustive vectors throughout. Windows
are 100 hits per branch on notes and public documents, 12 sources per
branch for conversations, returning five sources. The passage check
uses context one and a second citation; both are scored separately.

- [Question clauses](../../tallyho/question.blood): up to 256 analyzed
  words. Keep originals once at 1, function words at 0.04, selected
  question and status cues at 0.3. Add English stems or plural variants
  at 0.6 within the remaining budget. The default query builder stays
  available unchanged.
- [Sketch](../../tallyho/sketch.blood): 2,048 dimensions stored as I8;
  English/French stop words, folding and English stemming. Assign up to
  1,536 dedicated coordinates by descending document frequency, then
  stem order. Use log TF and square-root smoothed IDF. Two signed
  projections carry unseen stems at half fallback weight and four-byte
  prefixes at 0.65 times log TF. Normalize before storage. Fit this and
  default LSA on up to 2,048 evenly spaced documents per index; for
  conversations fit on passages and reuse the model for whole sources.
- [Evidence](../../tallyho/evidence.blood): check one distinct code within
  the first eight eligible IDs of each branch. The other branch’s best
  passage can also supply the code. Only compare status for the two
  leading documents, using cosine if both have vector scores and shared
  lexical scores otherwise. For inferred earlier
  or current intent without a single code, consider up to four eligible
  citations from a source's winning branch. Require at least half the
  original lexical score or a cosine within 0.15 of the winner. Prefer
  a supplied value of the requested kind when status is no worse and
  unconflicted. Only explicit temporal intent uses chronology to break
  ties. Literal and explicit preferences keep the original pair.
- [Answer checks](../../tallyho/answer.blood): `Auto` uses cosine for the
  pretrained model (floor 0.72, gap 0.03, supported promotion tolerance
  0.08). It uses the [term test](../hybrid.md#decide-whether-to-show-an-answer)
  for LSA and sketch. The same test applies to `search_notes`. Require
  independent topical evidence or a code with a supplied value. Keep
  the positive lexical score, coverage and 1.4 lead rules and their
  status/code exceptions. Validate recognized [units](../../tallyho/quantity.blood),
  counted nouns, codes, names, colors and calendar/clock cues against
  the question. Include every unprojectable or skipped row. With a
  missing local projection, count a vector miss and retain lexical
  ordering for fusion. `questions` still assesses lexical evidence.
  Record missing decisions as abstentions.

The linked source at this commit is authoritative for the vocabularies,
tie rules, budgets and guards. Evaluate with the [independent document
checks](../../tests/recall/report.py), [citation checks](../../tests/recall/passages.py)
and [score replay](../../tests/recall/passage_scores.py). Compare cosine
scores against decoded pretrained coordinates. Replay passage scores
only for exhaustive, full-width pretrained F32 reports, using each CLI
for its own lexical windows and the candidate CLI for `questions`.
Check structure, counts and fallback pages for the other passage runs.
Check lexical scores separately for each query plan. The checks verify ranks, eligible
citations, scores and decision constraints; they cannot establish whether
a note actually answers a question.

## Frozen bytes

The [first freeze](retrieval-014-plan.md) records the source fixtures.
The table gives SHA-256 of the full encoded JSON (including timing
fields) and the concatenated little-endian F32 coordinates, documents
then questions in input order. Check raw coordinates separately from
`report.py`’s canonical JSON digest. Re-encoding can change timings.

| Input | Encoded JSON | Coordinates |
| --- | --- | --- |
| Notes | `d874f3e8ec0fb5353062f7ed620f8956477c059b8aaade87c77c1985518d6286` | `3cfaa0ce580a7acdb2ed9c0a1641a6c7aed96f7d9a8a80e2f3a865d67cd22c96` |
| Conversations | `7bae98a701d4d546320cd44263a9d9c9620f1fdc7f0b9fa2fcd86d43ca2b4bee` | `bc98159a935a6298ed7f62185868d533b63b5976aa79731d9258fbea6e52a3b7` |
| Longer conversations | `b42005ffcaa05ae1a6309587a3a15a6019758c03cf0eec5a2407bf29b99830c7` | `feb84e8c00a78f843711b86988e088930366d88b7d42b0d369c57f8353b5ab41` |
