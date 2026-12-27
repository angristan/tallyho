# Tallyho 0.14: when to show a note or a conversation reply

Keep `Auto` with the original clauses for pretrained search. On the
confirmation set, `questions` with `Expanded` raised note precision from
82.6% to 84.1% but withheld four correct answers. With the original
clauses, `Expanded` lost one first reply in ordinary conversations and
five in longer ones. **Offering a second citation recovered all five
losses on the long set.** Adjacent context recovered none there.

For lexical search, try question clauses when showing a list: they
found more notes and replies in both studies. Check the source before
presenting a direct answer. On confirmation, `questions lexical` showed
nine notes and only three were correct. Abstention still leaves the
ranked list available.

[Counts, decisions and paired comparisons](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-014.json) ·
[Public document retrieval](public-014.md) ·
[Reproduce](#reproduce-the-comparisons)

To try the lexical comparison, see [a question over a text-only
conversation](../conversations.md#ask-a-question-without-vectors) or
[searching short notes](../hybrid.md#search-short-notes-without-a-vector).
In the follow-up, the benchmark's `questions` option requests both
`question_clauses` and `Expanded` evidence. Embedded callers choose
them independently. To show another exchange from the same source,
set `second_match: true` on a passage query.

## What changed between studies

| Study | Fixture freeze | Method freeze | Primary comparison against 0.13 (`13a6a31`) |
| --- | --- | --- | --- |
| First | [efa0abe](retrieval-014-plan.md) | [f6e50bf](retrieval-014-candidate.md) | Pretrained `questions` for notes; original clauses for conversations. Both used the first candidate's new evidence rules. |
| Confirmation | [f2eb48f](retrieval-014-confirm.md) | [34741d2](retrieval-014-follow-up.md) | Pretrained `questions` for notes; `expanded` for conversations. Both opt into revised evidence rules. |

The first losses prompted the opt-in design. In the follow-up, original
clauses with pretrained `Auto` matched 0.13 on every query in confirmation
and in a **compatibility replay** of the first set. This includes hits,
scores, citation order and note decisions, ignoring timings. The replay
adds no judgments. Local LSA now uses a different answer check.

The two studies used separate fictional English and French inputs,
reviewed before scoring. Each has related questions within four note
scopes and 28 conversations. Earlier fixtures and NFCorpus development
informed the methods. Small differences here do not predict performance
on a new collection. A correct answer means retrieving the designated
note or assistant reply; the checks cannot establish factual accuracy.

## Notes: rank and answer separately

Each study has 80 questions with one target, 32 about a related but
unsupported fact (near) and 16 whose answer exists only in another
scope (scope). Each process saw just its own 28 notes. A scope error
means showing an in-scope distraction. No other scope was searchable.

Rank gives first / top-five hits out of 80 after evidence selection.
**Correct** and **wrong** count shown targets and distractions on the
80 positives. Near and scope count false returns. Abstentions span all
128 questions. Precision is correct / all shown; coverage is correct / 80.
Q means `questions`. Original lexical runs measured ranking only.

| Study and method | Rank | Correct | Wrong | Near | Scope | Abstain | Precision | Coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First · 0.13 pretrained | 75/80 | 62 | 0 | 13 | 9 | 44 | 73.8% | 77.5% |
| Original clauses, candidate pretrained | 73/80 | 56 | 1 | 8 | 9 | 54 | 75.7% | 70% |
| **Q pretrained** | 73/80 | 56 | 1 | 8 | 9 | 54 | 75.7% | 70% |
| Original lexical, both | 36/55 | — | — | — | — | — | — | — |
| Q lexical | 41/58 | 13 | 2 | 7 | 3 | 103 | 52.0% | 16.25% |
| 0.13 LSA | 29/49 | 24 | 15 | 15 | 7 | 67 | 39.3% | 30% |
| Original clauses, candidate LSA | 30/49 | 11 | 1 | 6 | 3 | 107 | 52.4% | 13.75% |
| Q LSA | 30/49 | 12 | 1 | 7 | 3 | 105 | 52.2% | 15% |
| Q sketch | 44/60 | 13 | 2 | 7 | 3 | 103 | 52.0% | 16.25% |
| **Confirmation** · 0.13 / Auto pretrained | 76/80 | 57 | 0 | 10 | 2 | 59 | 82.6% | 71.25% |
| **Q pretrained** | 76/80 | 53 | 0 | 8 | 2 | 65 | 84.1% | 66.25% |
| Original lexical, both | 24/43 | — | — | — | — | — | — | — |
| Q lexical | 29/48 | 3 | 3 | 3 | 0 | 119 | 33.3% | 3.75% |
| 0.13 LSA | 18/37 | 13 | 27 | 12 | 6 | 70 | 22.4% | 16.25% |
| Auto LSA | 18/37 | 3 | 1 | 2 | 0 | 122 | 50.0% | 3.75% |
| Q LSA | 18/39 | 3 | 2 | 2 | 0 | 121 | 42.9% | 3.75% |
| Q sketch | 35/48 | 3 | 3 | 2 | 0 | 120 | 37.5% | 3.75% |

- **First:** Q pretrained gained zero and lost two first hits. It gained
  zero and lost six correct returns: four quantities, one historical
  question and one translation. It also showed one wrong target.
- **Confirmation:** no first-hit gains or losses. Q pretrained gained
  zero and lost four correct returns: two quantities, an identifier
  and a translation. It avoided two near errors.
- **Across languages:** both pretrained comparisons ranked 19/20 first
  and went from 13 to 12 correct returns. English questions targeting
  French went from 6 to 5 of 8 first study, 8 to 7 of 10 confirmation.
  French questions targeting English stayed at 7/12 and 5/10 respectively.
  Q lexical, LSA and sketch ranked 1, 0 and 3 first in the first study
  and 1, 0 and 2 in confirmation. None showed a correct translation.

The distinction between finding and showing a note matters most for
quantities. The pretrained methods ranked **all 12** numerical targets
first in each study. Q still cut correct returns from 12 to 8 in the
first study and from 11 to 9 in confirmation. On confirmation, both
methods returned the right note for eight of 12 questions about a
correction and five of 12 about a decision. Q lexical doubled first
hits on numerical questions from three to six, yet showed no correct
quantity.

### When the list still helps

Here are three examples from the [confirmation notes](../../tests/recall/notes-014-confirm.json).

- **A useful promotion.** Before evidence selection, question clauses
  raised lexical first hits from 36 to 41 in the first study and 24 to
  28 in confirmation. The 29th hit came from `Earlier`: for a question
  about what a bell meant before a landslide (`0999f0ff5ee24ba4`), it
  moved the note about the ferry docking from second to first. The
  assessment was still `Weak`.
- **A missed answer.** Asked how many 500 ml flasks could still be
  filled (`4dda56ab03864662`), both pretrained runs ranked the note
  saying “forty standard half-litre bottles” first. Q returned
  `MissingValue` where `Auto` returned `Show`.
- **A useful abstention.** The French question `46145ac4eba34359`
  asked for a date. The roofer's note explained how to prepare for
  the visit but gave no date. Here the same change from `Show` to
  `MissingValue` avoided a false answer.

### Four alternative rules for showing the pretrained winner

Always shows any winner. Agreement requires both branches to rank it
first. Score and gap use the [frozen strict cosine thresholds](retrieval-014-candidate.md#matched-comparisons).
Each rule uses the same evidence winner as its row's native method.
Identical counts share a row. Errors are wrong / near / scope.

| Study and rule | Correct | Errors | Abstain | Precision | Coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| First · always, 0.13 | 75 | 5/32/16 | 0 | 58.6% | 93.75% |
| Always, candidate original or Q | 73 | 7/32/16 | 0 | 57.0% | 91.25% |
| Agreement, 0.13 | 35 | 0/22/6 | 65 | 55.6% | 43.75% |
| Agreement, candidate original | 35 | 0/21/6 | 66 | 56.5% | 43.75% |
| Agreement, Q | 40 | 0/22/7 | 59 | 58.0% | 50% |
| Score, all | 1 | 0/0/0 | 127 | 100% | 1.25% |
| Gap, all | 15 | 0/2/0 | 111 | 88.2% | 18.75% |
| **Confirmation** · always, all | 76 | 4/32/16 | 0 | 59.4% | 95% |
| Agreement, 0.13 / Auto | 24 | 4/25/4 | 71 | 42.1% | 30% |
| Agreement, Q | 28 | 4/29/5 | 62 | 42.4% | 35% |
| Score, all | 1 | 0/1/0 | 126 | 50% | 1.25% |
| Gap, all | 11 | 0/6/0 | 111 | 64.7% | 13.75% |

### Pretrained ranking before evidence selection

First / top-five hits out of 80. The default reciprocal rank fusion
(RRF) uses equal weights and constant 60. Other weights are lexical
to vector; weighted RRF uses constant 1.

| Study and clauses | Vector | Default | Relative 1:4 | RRF 1:2 | RRF 1:6 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First · original | 76/80 | 52/62 | 73/80 | 72/80 | 76/80 |
| First · Q | 76/80 | 55/62 | 71/80 | 71/80 | 76/80 |
| Confirmation · original | 75/80 | 39/55 | 71/80 | 70/80 | 75/80 |
| Confirmation · Q | 75/80 | 45/57 | 68/80 | 67/80 | 75/80 |

## Conversations: the right source can cite the wrong exchange

Each column counts hits out of 112 at **ordinary / long** length.
Whole ranks complete conversations. Source ranks conversations by
matching exchanges. Reply requires the target in the first citation
of the first source. Second allows its other match; context instead
allows the first citation's immediate neighbors. Both include first
hits, so their gains cannot be added. The long control inserts 64
exchanges per source (171 → 1,963 first study; 182 → 1,974 confirmation)
and reuses the same questions.

| Study and evidence method | Whole | Source | Reply | With second | With context |
| --- | ---: | ---: | ---: | ---: | ---: |
| First · 0.13 pretrained | 111/84 | 112/110 | 106/104 | 112/110 | 106/104 |
| **Candidate pretrained, original** | 111/84 | 112/110 | 102/99 | 112/110 | 103/99 |
| Q pretrained | 111/84 | 112/110 | 102/99 | 112/110 | 103/99 |
| 0.13 lexical | 84/84 | 78/79 | 71/73 | 78/78 | 72/73 |
| Candidate lexical, original | 84/84 | 78/79 | 71/72 | 78/78 | 72/72 |
| Q lexical | 92/92 | 86/86 | 76/76 | 83/82 | 80/76 |
| 0.13 LSA | 21/3 | 34/9 | 29/2 | 33/7 | 29/2 |
| Candidate LSA, original or Q | 21/3 | 34/9 | 29/2 | 33/7 | 30/2 |
| Q sketch | 91/90 | 86/87 | 76/74 | 83/83 | 79/74 |
| **Confirmation** · 0.13 / Auto pretrained | 91/66 | 105/104 | 97/97 | 102/101 | 101/97 |
| **Expanded pretrained, original** | 91/66 | 105/104 | 96/92 | 102/101 | 101/92 |
| Q pretrained | 91/66 | 105/104 | 96/92 | 102/101 | 101/92 |
| Original lexical, 0.13 / Auto / Expanded | 70/66 | 55/50 | 46/40 | 50/45 | 51/40 |
| Q lexical | 75/74 | 70/71 | 57/53 | 66/62 | 62/53 |
| LSA, all | 12/12 | 20/6 | 12/1 | 16/1 | 16/1 |
| Q sketch | 68/62 | 68/61 | 55/44 | 62/50 | 60/44 |

**First:** the primary candidate gained one first reply and lost five
at ordinary length, then gained one and lost six at long length. The
ordinary losses were three corrections and two historical questions.
Of 16 translations, 0.13 found 16/14 and the candidate 16/13. The long
loss was a French question targeting English.

**Confirmation:** `Expanded` gained none and lost one ordinary reply.
Asked how many uprights needed replacing, it cited a trail switchback
instead of the [17 marked posts](../../tests/recall/conversations-014-confirm.json)
(question `a72c13a0b`). At long length it gained none and lost five:
two quantities, two historical questions and a decision. Both policies
found 14/13 translations (English questions 7/6, French 7/7, each
out of eight). Q lexical found 3/3 translations in the first study
and 1/1 in confirmation; Q sketch found 2/3 and 1/1. LSA found none.

### Where lexical search gained replies

These are first replies out of **16 per group**, original 0.13 lexical
→ Q lexical with the study's evidence rules. Each row uses all 112
questions. The same questions recur in the long version.

| Study and length | Corrections | Decisions | Quantities | Historical | Paraphrases | Identifiers | Translations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First, ordinary | 13 → 15 | 7 → 9 | 14 → 14 | 14 → 14 | 8 → 6 | 15 → 15 | 0 → 3 |
| First, long | 13 → 15 | 7 → 9 | 15 → 14 | 15 → 14 | 9 → 6 | 14 → 15 | 0 → 3 |
| Confirmation, ordinary | 8 → 12 | 5 → 6 | 12 → 12 | 9 → 9 | 4 → 7 | 8 → 10 | 0 → 1 |
| Confirmation, long | 8 → 11 | 3 → 6 | 11 → 12 | 8 → 8 | 3 → 6 | 7 → 9 | 0 → 1 |

On confirmation, Q lexical gained 14 ordinary replies and lost three.
On the long version it gained 17 and lost four. Corrections and decisions
improved at both lengths in both studies. Paraphrases went in opposite
directions in the two studies. Each group is small, and a conversation
contributes several questions.

## Checks on the frozen runs

For notes, the [independent verifier](../../tests/recall/report.py)
recomputed 10,752 pretrained cosines per study from the stored F32 inputs.
The maximum absolute errors were 2.56 × 10⁻¹⁵ or less in the first
study and 2.11 × 10⁻¹⁵ or less in confirmation. No fitted query lacked
a projection. The citation checker recomputed the dense scores and
regrouped the lexical results returned by each revision's CLI.
It checked the source order, admissible citations and scores. It cannot
judge the meaning of a reply.

We also built each frozen comparison with the pinned Blood 0.0.24
toolchain. The 80 scoped note reports and 44 conversation reports
matched the Blood 0.0.23 query outputs after removing timings. Each
conversation report covers both whole sources and individual exchanges.
The [method freezes](#what-changed-between-studies) identify the builds
used in the tables. See [final verification](validation-014.md) for the
subsequent corrections and replay.

## Reproduce the comparisons

1. Build the matched native benchmark and CLI for each revision above
   using the [frozen build settings and encoder](retrieval-014-candidate.md).
   Check the fixture and coordinate hashes in the respective freezes.
   Use `notes-014` and `conversations-014`, then the `-confirm` files.
2. Follow the [isolated note replay](../recall-benchmark.md#compare-question-plans-and-isolated-scopes)
   and [conversation replay](../passage-benchmark.md#replay-questions-with-known-answers).
   Run `lexical`, `lsa` and exhaustive `768 F32` on identical inputs.
   Add `questions` for the candidates, including `questions sketch 2048`.
   Only the [follow-up](retrieval-014-follow-up.md#matched-runs) adds
   `--passages expanded lexical` and `--passages expanded 768 F32`.
3. Sum note counts before computing rates. Compare query IDs for gains
   and losses. Keep missing projections and skipped checks in the totals;
   no fitted query needed lexical fallback and no note evidence check
   was skipped. Use [report.py](../../tests/recall/report.py) for notes
   and [passages.py](../../tests/recall/passages.py) for citations.
   Independent [passage score replay](../../tests/recall/passage_scores.py)
   covers exhaustive pretrained F32 only. Use each revision's own CLI.

### Check the headline counts

From the repository root, use the saved results to compare pretrained
precision and coverage on the confirmation notes. `old-dense` is 0.13
and `new-dense` uses question clauses with `Expanded`. The second
command gives lexical first-reply hits before and after the change,
out of 112 at each length.

```sh
git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/retrieval-014.json |
jq '
  .studies.confirmation.notes as $n |
  ["old-dense","new-dense"][] as $run |
  $n.runs[$run].shown |
  {run:$run, correct, precision:(.correct / (.correct + .wrong + .near + .scope)),
   coverage:(.correct / $n.positive)}
'

git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/retrieval-014.json |
jq '
  .studies.confirmation.conversations | to_entries[] |
  {fixture:.key, first_replies:[
    .value.runs["13-lexical","new-lexical"].hit1_hit5["passage.lexical_evidence.answer"][0]
  ]}
'
```
