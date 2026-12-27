# Tallyho 0.15: when to use `AnswerType`

Try `AnswerType` if you show one answer from pretrained search. On these
fictional notes it raised precision from **86.6% to 93.5%** while keeping
the same 58 correct answers. It put the designated conversation reply
first for **68 instead of 66** questions at original length and **67
instead of 66** with extra exchanges. Both comparisons met the
[frozen criteria](retrieval-015-plan.md). If you already show a second
citation, the same replies were available under `Auto`.

The option preserves the original clauses and `Auto` order for notes
and conversation sources. It changes whether to show the winning note
and which exchange to cite first within a source. Abstaining leaves the
list available. `Auto` remains the default.

Without a pretrained encoder, the check gave **no improvement in correct
or false note returns**. Lexical search and the local sketch did improve
first citations, but even their best result was 16 of 112. These small
differences are descriptive. Questions share sources, and finding a
designated answer does not verify its truth.

[Group counts and paired query IDs](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-015.json) ·
[Frozen settings and input hashes](retrieval-015-candidate.md)

## Notes

Each of four isolated scopes has 28 notes and 32 questions. Across
scopes, 80 questions have targets, 32 ask about an unsupported fact
**near** the topic, and 16 have answers only in another **scope**.
A scope error means showing a distraction from the searchable scope.

Rank counts first / top-five hits out of 80 in the `evidence` list,
before the show decision. Correct and wrong count shown notes on
positive questions. Near and scope count false answers. Abstentions
cover all 128 questions. Precision is correct / shown; coverage is
correct / 80. Only `Show` counts as shown.

**Plain** is 0.14 with original clauses. **Q** is 0.14 `questions`,
which changes both clauses and evidence policy (`Expanded`). **Auto**
and **Types** are 0.15 `auto` and `types` with original clauses.

| Method | Rank | Correct | Wrong | Near | Scope | Abstain | Precision | Coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pretrained · Plain | 75/79 | 58 | 1 | 8 | 0 | 61 | 86.6% | 72.5% |
| Pretrained · Q | 75/79 | 55 | 1 | 3 | 0 | 69 | 93.2% | 68.75% |
| Pretrained · Auto | 75/79 | 58 | 1 | 8 | 0 | 61 | 86.6% | 72.5% |
| Pretrained · Types | 75/79 | 58 | 1 | 3 | 0 | 66 | 93.5% | 72.5% |
| Lexical · Plain | 47/57 | — | — | — | — | 128 | — | — |
| Lexical · Q | 50/61 | 12 | 0 | 3 | 0 | 113 | 80.0% | 15% |
| Lexical · Auto | 47/57 | 10 | 0 | 2 | 0 | 116 | 83.3% | 12.5% |
| Lexical · Types | 47/57 | 10 | 0 | 2 | 0 | 116 | 83.3% | 12.5% |
| LSA · Plain | 39/57 | 8 | 0 | 1 | 0 | 119 | 88.9% | 10% |
| LSA · Q | 40/57 | 9 | 0 | 2 | 0 | 117 | 81.8% | 11.25% |
| LSA · Auto | 39/57 | 8 | 0 | 1 | 0 | 119 | 88.9% | 10% |
| LSA · Types | 39/57 | 8 | 0 | 1 | 0 | 119 | 88.9% | 10% |
| Sketch · Plain | 49/61 | 10 | 0 | 2 | 0 | 116 | 83.3% | 12.5% |
| Sketch · Q | 49/61 | 12 | 0 | 3 | 0 | 113 | 80.0% | 15% |
| Sketch · Auto | 49/61 | 10 | 0 | 2 | 0 | 116 | 83.3% | 12.5% |
| Sketch · Types | 49/61 | 10 | 0 | 2 | 0 | 116 | 83.3% | 12.5% |

Plain lexical has **no assessment**. Its 128 missing decisions count
as abstentions by convention. Use Auto as the matched lexical control.
All other runs assessed all 128 questions. No vector query lacked a
projection and no run flagged a skipped evidence check.

### What changed on the same questions?

- **Types vs Auto:** zero first-hit or top-five gains or losses for
  every method. Pretrained Types gained and lost zero correct returns,
  avoided five near errors and introduced none. One avoided error was
  a question about storage temperature (`f531aae1`). The wrong target
  and three near errors remained. Plain pretrained gave the same paired
  comparison. Plain and Auto also matched on all measured hits and
  returns for both locally fitted methods.
- **Q vs Plain:** pretrained Q avoided five near errors but lost three
  correct returns and gained none, all losses on quantities (11 to 8
  correct out of 12). Lexical Q gained five first hits and lost two,
  and gained four top-five hits with no losses. LSA gained one first
  hit. Other first and top-five hits had no paired changes. LSA and
  sketch gained one and two correct returns respectively, each adding
  one near error with no losses in either measure.
- **Translation:** for English questions targeting French notes, every
  pretrained run ranked 10/10 first and showed 9/10 correctly. For
  French targeting English the figures were 9/10 and 8/10. No method
  without pretrained vectors showed a correct translation. In each
  direction sketch ranked two first, lexical Q one and the others zero.

### Where the check helped

The pretrained improvement came from three of four scopes. In sorted
scope order, **correct / shown** went from 15/17 to 15/15, 13/14 to
13/13, 15/20 to 15/18 and 15/16 to 15/16. All five avoided errors
changed from `Show` to `MissingValue`. Two `Ambiguous` decisions also
became `MissingValue`; both already withheld the answer.

The [notes](../../tests/recall/notes-015.json) show the limit of
checking the kind of value. For `f531aae1`, percentages describe
humidity, so Types withheld the answer to a temperature question.
For `7bf83b4d`, a price for a bicycle trailer still passed a question
about a motorcycle fare. The other near errors asked for an engine
brand and a person's name. The wrong positive (`f4bc9f2a`) asked
about outdoor furniture and returned a lost-property decision.
Changing the display rule cannot move the right note into first place.

## Conversations

Each length uses the **same 112 questions** in seven groups of 16.
The original has 175 exchanges in 28 sources. Long adds 64 exchanges
per source. Read each length separately.

**Whole** counts first-source hits indexing entire conversations.
The remaining columns use exchange indexing. **Source** counts correct
first sources, **reply** counts designated assistant replies in the
first citation there, and **+/−** gives reply gains/losses against
Plain for that method and length. **With second** counts the first
citation or the separate second citation. **With adjacent** counts the
first citation or an immediate neighbor on either side. Both totals
include first hits. Their extra hits can overlap; the study did not
count the union of all three options or exclusive recoveries.

| Length | Method | Whole | Source | Reply | +/− | With second | With adjacent |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | Pretrained · Plain | 97 | 94 | 66 | — | 83 | 77 |
| Original | Pretrained · Q | 97 | 94 | 67 | 1/0 | 83 | 78 |
| Original | Pretrained · Types | 97 | 94 | 68 | 2/0 | 83 | 78 |
| Original | Lexical · Plain | 44 | 35 | 14 | — | 22 | 23 |
| Original | Lexical · Q | 51 | 46 | 14 | 3/3 | 24 | 23 |
| Original | Lexical · Types | 44 | 35 | 15 | 1/0 | 22 | 24 |
| Original | LSA · Plain | 15 | 16 | 10 | — | 13 | 14 |
| Original | LSA · Q | 15 | 16 | 10 | 0/0 | 13 | 14 |
| Original | LSA · Types | 15 | 16 | 10 | 0/0 | 13 | 14 |
| Original | Sketch · Plain | 49 | 44 | 12 | — | 27 | 25 |
| Original | Sketch · Q | 49 | 44 | 12 | 0/0 | 27 | 25 |
| Original | Sketch · Types | 49 | 44 | 16 | 4/0 | 27 | 27 |
| Long | Pretrained · Plain | 49 | 94 | 66 | — | 81 | 66 |
| Long | Pretrained · Q | 49 | 94 | 66 | 1/1 | 81 | 66 |
| Long | Pretrained · Types | 49 | 94 | 67 | 1/0 | 81 | 67 |
| Long | Lexical · Plain | 44 | 34 | 14 | — | 20 | 14 |
| Long | Lexical · Q | 50 | 47 | 15 | 6/5 | 20 | 15 |
| Long | Lexical · Types | 44 | 34 | 16 | 2/0 | 20 | 16 |
| Long | LSA · Plain | 5 | 11 | 3 | — | 6 | 3 |
| Long | LSA · Q | 5 | 11 | 3 | 0/0 | 6 | 3 |
| Long | LSA · Types | 5 | 11 | 3 | 0/0 | 6 | 3 |
| Long | Sketch · Plain | 47 | 44 | 10 | — | 21 | 10 |
| Long | Sketch · Q | 47 | 44 | 10 | 0/0 | 21 | 10 |
| Long | Sketch · Types | 47 | 44 | 13 | 3/0 | 21 | 13 |

Against Plain, Types gained or lost no first sources or hits with a
second citation in any run. With adjacent context, pretrained and
lexical each gained one at original length, sketch gained two and LSA
none, with no losses. At long length adjacent context added nothing
beyond the first reply. No vector run reported a missing passage query
embedding.

Both pretrained gains concerned quantities. The reply explaining a
three-metre shortage of bunting (`efea4c73`) moved up at both lengths.
The reply counting five dance sessions to reschedule (`4fa3744b`) moved
up only at original length. Pretrained Q broke even on long first
replies by gaining one and losing another. Lexical Q found more first
sources (17 gains / 6 losses original, 20 / 7 long), yet lost three
original first replies and five long ones.

For **English to French** and **French to English**, every pretrained
run found 5/8 first replies in each direction at each length. With the
second citation the counts were 6/8 and 6/8 original, 5/8 and 6/8 long.
Lexical, LSA and sketch found zero first replies in either direction.

## Ranking controls

Default reciprocal rank fusion (RRF) gives each branch equal weight
with constant 60. The vector evidence runs use lexical:vector weights
1:6 and constant 1. Here are the original-clause pretrained controls.
Notes show first / top-five hits; conversations show first source /
first reply with exchange indexing. Note counts precede assessment.

| Input | Default RRF | RRF 1:6 before evidence | Auto evidence | Types evidence |
| --- | ---: | ---: | ---: | ---: |
| Notes | 56/62 | 73/79 | 75/79 | 75/79 |
| Original conversations | 63/42 | 94/67 | 94/66 | 94/68 |
| Long conversations | 64/44 | 94/67 | 94/66 | 94/67 |

Auto lost one first reply on balance against unmodified 1:6 at each
length. Types finished one ahead at original length and tied on long.
The frozen comparison uses Auto. The separate
[public controls](validation-015.md#public-retrieval) check the same
ranking rules on collections with document relevance judgments.

## Reproduce the comparisons

1. Use the [fixtures](retrieval-015-plan.md) at `3a7effb`, baseline
   `df43665` and [candidate](retrieval-015-candidate.md) `bc1b113`.
   Build both native benchmarks and CLIs with Blood 0.0.23, static
   x86-64 Linux, generic CPU, `--release --opt 3 --lto off`.
2. Encode `tests/recall/notes-015.json` with the [offline encoder](../recall-benchmark.md#use-pretrained-vectors)
   and standard title handling. [Split by scope](../recall-benchmark.md#compare-question-plans-and-isolated-scopes)
   in sorted scope order, preserving tags and row order. Start a fresh
   process per scope and run. Sum counts before computing rates.
3. Feed `tests/recall/conversations-015.json` to both
   [export commands](../passage-benchmark.md#replay-questions-with-known-answers)
   on stdin: `--passages export` and `--passages export-long tests/recall/memory.json`.
   Encode each export separately. Verify coordinate hashes against the
   candidate and reuse identical inputs for both builds.
4. Repeat the examples below for every scope or length. `old` and `new`
   point to the two benchmark executables; `scope` and `layout` name
   one encoded input each. Capture each JSON output separately.

```bash
"$old" --recall 768 F32 < "$scope"
"$old" --recall questions 768 F32 < "$scope"
"$new" --recall auto 768 F32 < "$scope"
"$new" --recall types 768 F32 < "$scope"

"$old" --passages 768 F32 < "$layout"
"$old" --passages questions 768 F32 < "$layout"
"$new" --passages types 768 F32 < "$layout"
```

Repeat the unprefixed and `questions` controls on the new build.
Replace `768 F32` throughout with `lexical`, `lsa` and `sketch 2048`
in turn. Only pretrained runs need external vectors. Fit local methods
on each input's documents or passages alone. Use exhaustive vectors,
100 hits per branch on notes and 12 sources per branch on conversations.
Return five sources. Score `evidence` for notes and vector passage runs,
`lexical_evidence` for lexical passages. Pair by question ID. The
[JSON](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-015.json) stores first and top-five counts under
`runs` and changed IDs under `paired` for `notes`, `conv` and `long`.

Check [note reports](../../tests/recall/report.py) and
[conversation reports](../../tests/recall/passages.py). For exhaustive
pretrained F32, use the [independent passage replay](../../tests/recall/passage_scores.py)
with each revision's CLI for lexical scores.

**Post-freeze validator correction** (`7b157fb7f360c114e9a160617ca78620f11bb83c`).
For `whole relative query 39`, dividing by a narrow score range amplified
a tiny rounding difference in the independently computed cosine. The
validator now also replays the engine's operations in order in `f64`
to check the reported relative score. It retains the independent cosine
reference and requires agreement on the top-five source order and the
branch supplying each citation. Only the validator changed. The raw
cosine difference was at most `2.45e-15` on that page. With a range of
`0.006616`, the relative score differed by `1.04e-12`.

Both integrated host builds (`f358a30` and `e70b5b5`) reproduced all
88 candidate reports after removing timing fields, including every
answer and citation. The latter includes a checksum fix for a separate
[cached search API](../impact.md#reusing-a-validated-summary).
The [validation report](validation-015.md) covers the compiler replays.
