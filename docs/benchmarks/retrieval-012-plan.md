# Tallyho 0.12 retrieval protocol

Measure three outcomes separately: finding a relevant document, selecting
the answering exchange and deciding whether to show the first result as
an answer. The engine's default remains RRF with equal weights and
constant 60. All conversation data in this study are fictional.

## Freeze and inputs

1. Fix this protocol before scoring any new test questions. Use the
   [0.10 study](retrieval-010.md), earlier fictional fixtures and
   NFCorpus development for design and calibration. All their results
   are development results here, including previously held-out examples.
2. Independent authors write new notes and conversations. Have separate
   readers check labels, confusable alternatives and unsupported facts.
   They can fix ambiguities before scoring. Keep their wording and
   answers away from ranking development. Record final counts and SHA-256
   digests before running the comparisons.
3. Before evaluating, commit the candidate rules, weights, thresholds
   and controls. Structural checks, input export and offline embedding
   may precede this second freeze. Do not select settings on the new
   questions or suppress unfavorable results. Report any subsequent fix
   and which results it affects.

The notes target four scopes with 28 documents apiece, 80 answerable
questions and 48 negatives. Include paraphrases, identifiers, corrections,
decisions, historical questions and both directions of English/French
translation. A near miss shares a topic but lacks the requested fact.
A scope negative has an answer elsewhere. Search only the requested
scope. The conversation task targets 24 sources with 96 questions
labelled by replying message. Repeat it with 64 extra exchanges per
source using the [length control](../passage-benchmark.md). This repeat
adds no independent questions.

Use the complete BEIR test splits below, including zero judgments.
Use document title, newline and text. Ignore other metadata. Each topic
and every judged document must exist. In FiQA the query and document
number spaces are independent; equal numbers do not identify a self hit.
Do not exclude any ID in either collection.

| Collection | Documents | Questions | Judgments | Positive |
| --- | ---: | ---: | ---: | ---: |
| [FiQA](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/fiqa.zip) | 57,638 | 648 | 1,706 | 1,706 |
| [SciDocs](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scidocs.zip) | 25,657 | 1,000 | 29,928 | 4,928 |

Archive SHA-256, in table order:

```
32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02
96640201687767c9b1fcc5af7a80b90fb325b37fa25329c2586c25edcfa17ef1
```

## Comparisons

Use [native recall](../recall-benchmark.md) and
[passage search](../passage-benchmark.md). Supply the same exported
input bytes to each version for a given run. Include BM25, document-only
LSA and optional exhaustive cosine with the pinned EmbeddingGemma 2
270M Intel PTL checkpoint, search prompts and 768 F32 coordinates.
Use the [0.10 settings](retrieval-010-plan.md#frozen-comparisons) for
default RRF, weighted RRF, relative fusion, RRF 1:6 and `Auto`. Compare
against signed 0.11 `57146fabc7e333da74cdf8b8347f805c2a6dd68c`. For
larger public inputs adapt that benchmark's input bounds and batching
only. Neither engine needs a model to run. No group, split, source ID,
judgment, question position or out-of-scope text can be a ranking or
confidence feature. IDs remain available for identity and tie-breaking.

- **Confidence:** On the notes, assess the first proposed answer.
  Count accepted correct answers, accepted wrong answers to answerable
  questions, false returns on each negative group and abstentions. Report
  precision among answers shown and correct answers as a fraction of all
  positives. Compare the frozen native rule to always returning the same
  candidate, first-place agreement between lexical and cosine, and the
  [two transferred cosine cutoffs](../recall-benchmark.md#replay-the-transferred-cutoffs)
  separately. A gap requires two hits. Show the cost on cross-language
  questions. A high score is a retrieval signal, never proof of a fact.
- **Ranking:** Count first and top-five documents on positives, by group.
  Compare the candidate to 0.11 `Auto`, plain RRF 1:6, default RRF and
  cosine. On conversations, the primary outcome is the exact answering
  message first at each length. Also report first source, coverage with
  the second match and coverage with adjacent context. Keep 12 sources
  per branch and return five. Include the lexical-only control. Report
  right-to-wrong and wrong-to-right changes separately.
- **Public retrieval:** Compare relative fusion 1:4 against default RRF
  on mean nDCG@10 per collection, with linear gains. Also show Recall@100,
  hit@1, cosine, LSA and the two weighted RRF controls. Use 100 results per
  branch. Count better, tied (within `1e-14`) and worse questions. Keep
  unprojectable questions in the denominator. The public datasets have
  incomplete judgments and cannot measure whether to decline an answer.

Check IDs, eligibility, ordered scores, citations and metrics using the
[independent document](../../tests/recall/report.py) and
[conversation](../../tests/recall/passages.py) checks. Preserve input and
ranking fingerprints. Record skipped work and limitations. Time on these
small synthetic tasks is descriptive; use separate fixed snapshots for
performance comparisons.
