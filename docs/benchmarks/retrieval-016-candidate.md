# Tallyho 0.16 model-free retrieval candidate

This freezes the comparison in the [0.16 protocol](retrieval-016-plan.md).
The candidate is `9725ffe6171f2cd3b1036166316121208f380747`. The reference
is `dda0bc08efd5b9627a820177cd05989bdc81c450`. Neither engine has ranked
these 300 questions. Development used the 0.12, both 0.14 and 0.15
fictional studies and NFCorpus development. No pretrained encoder enters
this experiment.

## Runs

Use matched static Linux x86-64 builds, generic CPU, `--release --opt 3`
and LTO off. Compare with Blood 0.0.23 on the host. Repeat the fictional
study with Blood 0.0.25 in an offline VM, comparing within each compiler.
Use four Blood workers. Feed both versions the same bytes.

For each row use `lexical`, `lsa` and `sketch 2048` as suffixes. A blank
prefix means just the suffix. Keep the existing exact vector search,
the per-input fit from documents alone and the original note and
conversation windows.

| Builds | `--recall` prefix | `--passages` prefix | What it measures |
| --- | --- | --- | --- |
| Both | `auto` | | Original clauses with `Auto` and lexical fallback |
| Both | `questions` | `questions` | Question clauses with `Expanded` |
| Both | `types` | `types` | Original clauses with `AnswerType` |
| Candidate | `support` | `support` | Support clauses with `Support` |

**The primary comparison is reference Auto versus candidate Support
with lexical search alone.** The other runs are controls. Keep the
reference defaults. Count missing decisions and skipped evidence
checks separately. Do not claim a better answer policy if either
primary run has missing or skipped decisions or shows no answers.

- Split the notes into four inputs by scope before indexing. Keep the
  original order and all fields within each scope. Encode compact UTF-8
  JSON, `documents` then `queries`, with a trailing newline. Run one
  process per scope. Use `evidence` with 100 hits per branch, assess
  `Show` on the first hit and pool counts across scopes by question.
- Generate each conversation input once using the reference
  `--passages export` and `--passages export-long` with the
  [same filler](../../tests/recall/memory.json). Use `lexical_evidence`
  for lexical search and `evidence` for the two local models. Use the
  passage index, 12 sources per branch, five returned sources, one
  adjacent passage on either side and a separate second citation.
  A second citation or neighbor can recover a missed reply. Neither
  counts as a first-reply hit. Keep the two lengths separate.
- On both tasks keep default reciprocal rank fusion (equal weights,
  constant 60) separate from the evidence run (1:6 lexical to vector,
  constant 1, with preferences). Without a projection, use the lexical
  fallback. Keep all original scores and eligible documents for the
  matched controls.
- For each event, count gains and losses on paired question IDs. Apply
  the [decision rules](retrieval-016-plan.md#measures-and-decisions)
  to the pooled counts, comparing precision by cross multiplication.
  Break down positive hits, false returns and citation changes by group.
  Mark translations by question language → target language only for
  reporting. Do not use any of these labels in the search.
- Run the [note](../../tests/recall/report.py) and
  [passage](../../tests/recall/passages.py) validators. Independently
  replay the lexical citations with the corresponding CLI. Compare
  native controls across versions after removing timing fields and
  normalizing absent `support` to false. Keep any mismatches visible.

## Candidate rules

- [Build clauses](https://github.com/angristan/tallyho/blob/9725ffe6171f2cd3b1036166316121208f380747/tallyho/support_clauses.blood) from analyzed
  words. Start with `question_clauses`. Downweight additional generic
  words from 1 to 0.2. Add up to eight distinct ordered pairs of nearby
  subject terms (slop 2, boost 0.25), then at most 16 additional
  English or French inflections (boost 0.35). Stop at 256 clauses.
- [Check notes](https://github.com/angristan/tallyho/blob/9725ffe6171f2cd3b1036166316121208f380747/tallyho/support.blood) using complete identifiers,
  sentence boundaries, case-sensitive codes and distinct subject stems
  in 16 words. For numbers, colors and times require a compatible value
  in the window. Names and identifiers use the sentence. Keep the status
  of the strongest qualifying sentences. A matching value or status
  can reduce the required subject overlap. Normally require rank one
  and a lead of at least 1.4 times the strongest rival. Preserve the
  limited exceptions for exact codes, status and promoted candidates.
  The lexical and locally fitted runs use term evidence.
- [Select a reply](https://github.com/angristan/tallyho/blob/9725ffe6171f2cd3b1036166316121208f380747/tallyho/reply_support.blood) within the winning
  branch for up to eight leading sources. When a question has subject
  words and no code, consider up to four exchanges. Require an assistant
  reply and a shared subject in a user or assistant turn. Only assistant
  text supplies values or status. Require at least half the winning
  lexical score or a cosine within 0.08. For a change on topical overlap
  alone require at least 80% of the lexical score or the same cosine
  band. Preserve the branch maxima and offer the original winner as the
  second citation after a switch. Coded questions retain the existing
  [code selection](https://github.com/angristan/tallyho/blob/9725ffe6171f2cd3b1036166316121208f380747/tallyho/passage_choice.blood) with assistant
  checks for values and status.

## Public ranking controls

On the host, compare `auto` and `questions` across builds and add
`support` on the candidate, using all three suffixes. Use all eight
[pinned exports](../../tests/ir.py): NFCorpus development and test,
SciFact, ArguAna, FiQA, SciDocs, CQADupStack Android and Webmasters.
Keep truncation, self-exclusion and all query budgets unchanged.
Report nDCG@10, MRR@5 and recall@100 for lexical, vector and fusion
results. For ArguAna give the 1,401-query export and a second mean
with five zero contributions over 1,406. These judgments measure
document relevance. They cannot establish answer accuracy.
