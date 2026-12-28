# Tallyho 0.16: finding a reply without a model

For conversation search, try [support clauses](../retrieval/hybrid.md#check-for-local-support)
with the [`Support` evidence check](../retrieval/conversations.md#read-the-evidence).
On 140 fictional questions, the right conversation came first **108
times instead of 94**. Its first citation contained the designated
reply **59 times instead of 55**. Showing a second citation raised
coverage to **84 instead of 72**.

For short notes, keep `Auto`. The frozen `Support` candidate found more
targets in the first five hits, but recommended showing **26 correct
answers instead of 31**. Precision fell from **60.8% to 57.8%**.
The [corrected build](#after-the-freeze) showed 25 correct answers.
Neither setting found a reliable answer across languages. Keep the
ranked list available for browsing.

[Paired counts and fingerprints](retrieval-016.json) ·
[Protocol and judgments](retrieval-016-plan.md) ·
[Frozen candidate](retrieval-016-candidate.md) ·
[Public rankings](public-016.md)

## Reading the comparison

The primary comparison uses only indexed text: 0.15 `Auto` with the
original clauses versus 0.16 `Support` with support clauses. The latter
adds nearby word pairs and English and French variants. It can select
another exchange within a source and can withhold an answer even if
the top note has a clear lead. The result measures those choices together.

We generated the fictional [conversations](../../tests/recall/conversations-016.json)
and [notes](../../tests/recall/notes-016.json) independently. Reviewers
checked the targets and distractors. We froze the material and then the
candidate and scoring rules before running either version. Several
questions share a source. These synthetic judgments measure agreement
with the specified targets; they cannot establish factual accuracy or
predict results on a personal history.

## Conversation citations

The original 35 conversations contain 243 exchanges. The long version
interleaves 64 additional exchanges per source, for 2,483 in total.
Both lengths use the same questions and judgments. A correct **source**
can still cite the wrong exchange. **With second** credits the first
citation or a second one from the same source when available. Set
[`second_match: true`](../../tallyho/retrieval/passage_search.blood) to request
it. The benchmark did so and `Support` returned a second citation for
139 of the 140 original questions. **With context** credits the first
citation or an adjacent exchange. Both measures include the first-reply
hits and can overlap.

| Length | Measure, out of 140 | Auto | Support | Gained | Lost |
| --- | --- | ---: | ---: | ---: | ---: |
| Original | Source | 94 | 108 | 17 | 3 |
| Original | Reply | 55 | 59 | 12 | 8 |
| Original | With second | 72 | 84 | 16 | 4 |
| Original | With context | 67 | 74 | 16 | 9 |
| Long | Source | 89 | 110 | 24 | 3 |
| Long | Reply | 55 | 59 | 14 | 10 |
| Long | With second | 71 | 78 | 15 | 8 |
| Long | With context | 55 | 59 | 14 | 10 |

`Support` met the [citation criterion](retrieval-016-plan.md#measures-and-decisions)
at both lengths. The 59 first replies were not identical: 54 questions
succeeded at both lengths, five only at the original length and five
only with the extra exchanges. On the long inputs, adjacent context
recovered no additional replies. The separate second citation recovered 19.

The group results show the cost of the new preference. More questions
about corrections and numbers reached the right reply. On long histories,
questions about an earlier decision lost four first replies even though
the source count fell by only one. Values are **Auto → Support**.
Directions run from the question language to the target language.

| Group | Questions | Source | Reply | Long source | Long reply |
| --- | ---: | ---: | ---: | ---: | ---: |
| Corrections | 20 | 13 → 20 | 5 → 7 | 10 → 20 | 4 → 6 |
| Decisions | 20 | 15 → 15 | 7 → 8 | 16 → 17 | 8 → 9 |
| Historical | 20 | 19 → 19 | 11 → 10 | 19 → 18 | 13 → 9 |
| Identifiers | 20 | 17 → 18 | 14 → 14 | 16 → 18 | 13 → 14 |
| Numbers | 20 | 18 → 20 | 12 → 15 | 18 → 20 | 12 → 16 |
| Paraphrases | 20 | 12 → 15 | 6 → 5 | 10 → 14 | 5 → 5 |
| English → French | 10 | 0 → 0 | 0 → 0 | 0 → 1 | 0 → 0 |
| French → English | 10 | 0 → 1 | 0 → 0 | 0 → 2 | 0 → 0 |

## Short notes

We used four separate indexes, each with 36 notes and 40 questions.
Of the 160 questions, 96 have a target in the selected index. Another
40 have topically similar notes that lack support. The remaining 24
have answers only in another scope. A false return on these questions
means showing a distraction within the selected scope.

| Outcome | Auto | Support | Gained | Lost |
| --- | ---: | ---: | ---: | ---: |
| First hit correct / 96 | 55 | 57 | 8 | 6 |
| In first five / 96 | 73 | 77 | 5 | 1 |
| Correct answer shown / 96 | 31 | 26 | 7 | 12 |
| Wrong answer shown on a positive / 96 | 1 | 1 | 1 | 1 |
| Unsupported answer shown / 40 | 19 | 18 | 3 | 4 |
| Wrong-scope distraction shown / 24 | 0 | 0 | 0 | 0 |
| All answers shown / 160 | 51 | 45 | 11 | 17 |
| Abstentions / 160 | 109 | 115 | 17 | 11 |

Gained and lost count the event named on the left, including when
that event is an error. Every primary query received a decision.
`Show` alone recommends an answer. Precision is correct / shown;
correct coverage is correct / 96. Coverage fell from **32.3% to 27.1%**.
The [answer criterion](retrieval-016-plan.md#measures-and-decisions)
failed on both measures.

| Positive group | Questions | First hit | Top five | Correct shown |
| --- | ---: | ---: | ---: | ---: |
| Corrections | 16 | 14 → 14 | 16 → 16 | 7 → 6 |
| Decisions | 16 | 11 → 12 | 16 → 16 | 10 → 8 |
| Historical | 12 | 9 → 7 | 12 → 12 | 4 → 4 |
| Identifiers | 8 | 8 → 8 | 8 → 8 | 7 → 4 |
| Numbers | 8 | 7 → 8 | 8 → 8 | 3 → 4 |
| Paraphrases | 12 | 5 → 7 | 10 → 11 | 0 → 0 |
| English → French | 12 | 1 → 1 | 3 → 5 | 0 → 0 |
| French → English | 12 | 0 → 0 | 0 → 1 | 0 → 0 |

For identifiers, both methods ranked all eight targets first, but the
stricter policy withheld three more correct answers. For paraphrases,
even the seven first-place hits under `Support` produced no answer.
A user browsing several hits can benefit when a single-answer interface
would abstain.

## Controls

These controls use the same judgments. The LSA and sketch models fit
only the documents in each input. Neither needs a pretrained model.
`Questions` uses question clauses with `Expanded`; `Types` preserves
the original terms with `AnswerType`. For notes, read `evidence`.
For conversations, the validator reports `passage.lexical_evidence`
for the lexical comparison and `passage.evidence` for the two local
models. In native output select the corresponding `method` in
[`passage.methods[]`](../../bench/passages_rank.blood). The vector runs use
the frozen evidence weights and lexical fallback. Default reciprocal
rank fusion is unchanged.

| Method | Policy | Notes first / top five | Correct / shown | Source / reply | Long source / reply |
| --- | --- | ---: | ---: | ---: | ---: |
| Lexical | Auto | 55 / 73 | 31 / 51 | 94 / 55 | 89 / 55 |
| Lexical | Questions | 57 / 77 | 32 / 57 | 105 / 57 | 106 / 56 |
| Lexical | Types | 55 / 73 | 32 / 52 | 94 / 55 | 89 / 55 |
| Lexical | Support | 57 / 77 | 26 / 45 | 108 / 59 | 110 / 59 |
| LSA | Auto | 52 / 71 | 29 / 44 | 30 / 18 | 19 / 4 |
| LSA | Questions | 52 / 72 | 27 / 45 | 30 / 18 | 19 / 4 |
| LSA | Types | 52 / 71 | 29 / 44 | 30 / 18 | 19 / 5 |
| LSA | Support | 50 / 72 | 22 / 37 | 30 / 20 | 19 / 6 |
| Sketch 2048 | Auto | 59 / 83 | 31 / 48 | 98 / 54 | 94 / 51 |
| Sketch 2048 | Questions | 60 / 83 | 30 / 53 | 98 / 55 | 94 / 52 |
| Sketch 2048 | Types | 59 / 83 | 32 / 49 | 98 / 56 | 94 / 52 |
| Sketch 2048 | Support | 60 / 83 | 25 / 44 | 98 / 60 | 94 / 55 |

`Types` showed one more correct lexical answer with the same number
of false returns as `Auto`. It was a secondary comparison. The
sketch found six more note targets in the first five than lexical
`Support`, but also recommended one fewer correct answer. LSA lost
many conversation sources, especially on the long inputs.

## After the freeze

The tables above describe `9725ffe`, the frozen candidate. Later tests
uncovered errors around Unicode separators, quantities with attached
units, manufacturer names, identifiers and grouped phone numbers.
We corrected those cases in `39c9138` and `4b5a00d` and kept the
[replay](replay-016.json) separate. These questions are no longer blind.

One question changed in all three `Support` runs: `525d3540` asks
which side of a balcony gets the odd seat numbers. The target still
ranked first. Excluding “numbers” from subject matching reduced the
evidence for the answer, changing `Show` to `Weak`. The lexical run
now shows 25 correct answers out of 44 (56.8% precision, 26.0% correct
coverage), with seven gains and 13 losses against `Auto`. LSA shows
21 of 36 and the sketch 24 of 43. The conversation results, rankings
and other decisions stayed the same.

## Reproduce

Use the [benchmark builds](methods/search.md#prepare-the-workspace) from
the two [frozen revisions](retrieval-016-candidate.md). Run the commands
from the frozen **0.16 candidate checkout**, which contains both fixtures
and the validators for `Support`. Use four workers and the static release
executables. Split the note fixture by sorted
scope, preserving document and query order. Each input is a compact
UTF-8 object with `documents` followed by `queries` and a trailing
newline. Generate both conversation inputs once with the 0.15 binary.
The [fingerprints](retrieval-016.json) cover all six input files.

```bash
# old and new are the 0.15 and frozen 0.16 benchmark executables.
# work is a new, empty private directory.
set -euo pipefail
export BLOOD_THREADS=4
jq -c '
  . as $all
  | ([.queries[].scope] | unique[]) as $s
  | {documents: [$all.documents[] | select(.scope == $s)],
     queries: [$all.queries[] | select(.scope == $s)]}
' tests/recall/notes-016.json > "$work/scopes.jsonl"
i=0
while IFS= read -r line; do
  scope="$work/n$i.json"
  printf '%s\n' "$line" > "$scope"
  "$old" --recall auto lexical < "$scope" > "$work/n$i-auto.json"
  "$new" --recall support lexical < "$scope" > "$work/n$i-support.json"
  python3 -ISB tests/recall/report.py "$scope" \
    "$work/n$i-auto.json" "$work/n$i-support.json"
  i=$((i + 1))
done < "$work/scopes.jsonl"
test "$i" = 4

src=tests/recall/conversations-016.json
"$old" --passages export < "$src" > "$work/short.json"
"$old" --passages export-long tests/recall/memory.json < "$src" > "$work/long.json"
for length in short long; do
  "$old" --passages lexical < "$work/$length.json" > "$work/$length-old.json"
  "$new" --passages support lexical < "$work/$length.json" > "$work/$length-new.json"
  python3 -ISB tests/recall/passages.py "$work/$length.json" \
    "$work/$length-old.json" "$work/$length-new.json"
done
```

The [note](methods/recall.md) and [passage](methods/passages.md)
validators checked all 21 combinations across both builds: nine on 0.15,
twelve on the frozen candidate. We also ran `passages.py --reference-th`
with each matching CLI on its lexical reports. The source score checks
had zero maximum error. The nine shared controls agreed across revisions.
All 126 normalized outputs agreed between Blood 0.0.23 on Linux and
0.0.25 in an offline Linux VM. Normalization removes timings and a false
`support` flag; it retains scores, IDs, answers and citations.
For the correction replay, substitute the benchmark and matching CLI
at `4b5a00d50cdddef09d153d71f0d730fe02bd7469` for the frozen candidate.
