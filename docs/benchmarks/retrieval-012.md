# Finding an answer and deciding when to show it in Tallyho 0.12

On 96 new questions about fictional conversations, the opt-in `Auto`
preference put the correct exchange first **73 times**, up from
69 on short histories and 68 on long ones. Showing the second match
helped more: both versions covered **79 of 96** at either length.

On a separate set of short notes, the preference lost one first-place
answer. The new assessment recommended showing 71 answers, of which
64 were correct. All seven false returns came from questions without
an answer in the permitted collection. The rule worked poorly with
local LSA. Leave it off until you have tested your own question mix
and embedding model.

[Results and fingerprints](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-012.json) ·
[Protocol](retrieval-012-plan.md) · [Frozen candidate](retrieval-012-candidate.md) ·
[Engine measurements](performance-012.md)

## Study design

We kept the [0.10 results](retrieval-010.md) as development data.
Independent authors wrote the new notes and conversations. Separate
readers checked labels and ambiguous alternatives before scoring.
There are 224 distinct fictional questions. No personal histories
entered the study. For public retrieval we used two full BEIR test
splits with 1,648 questions in total.

- **Retrieval** produces a ranked list. The default still combines
  lexical and vector ranks with equal weights and RRF constant 60.
  RRF 1:2 and 1:6 use constant 1. Relative fusion uses weights 1:4 on
  normalized scores. Weights always run from lexical to vector.
- **Selection** can change the winner or the exchange cited for a
  source. For the `Auto` rows we start from RRF 1:6, except where
  marked lexical. The [frozen rules](retrieval-012-candidate.md#what-to-compare)
  recognize identifiers, corrections, changes of status and requests
  for specific kinds of values in English and French.
- **Assessment** adds a decision to a document result. Only `Show`
  counts as a returned answer. We counted all 128 questions in this
  test, including negatives and any skipped assessments. Assessment
  leaves the ranked results intact.

We used BM25 alone, 16-dimensional LSA fitted on documents, and
exhaustive cosine over 768-dimensional F32 vectors. “Pretrained”
denotes EmbeddingGemma 2 270M on the Intel PTL NPU. Its offline
encoder is optional. Tallyho itself runs without a model or service.
The tables focus on pretrained results unless they name a different
encoder. No HNSW approximation enters these comparisons.

## When to show a note as an answer

The [notes](../../tests/recall/notes-012.json) cover four fictional
collections of 28 documents. Each question can search only one collection.
There are 80 answerable questions, 32 near misses about a related topic
and 16 questions with an answer in a different collection.

With pretrained vectors, the [native assessment](../hybrid.md#decide-whether-to-show-an-answer)
recommended showing 71 answers. **64 were correct (90.1%)**, covering
80% of all answerable questions. The seven mistakes were on questions
with no answer in scope. Of the 57 abstentions, 41 avoided a false
return, six avoided a wrong target and ten withheld the correct note.
Applications can still show the ranked page for browsing.

Every row below starts with the same proposed answer: the winner of
RRF 1:6 with 0.12 `Auto`. “Wrong” means a different note won an
answerable question. The next two columns count answers shown on the
two kinds of negative. The last column counts correct answers shown on
24 cross-language questions.

| Rule | Shown | Correct | Wrong | Near | Scope | Abstain | Precision | Correct / 80 | Cross-language |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Always | 128 | 74 | 6 | 32 | 16 | 0 | 57.8% | 92.5% | 22 |
| Both branches also rank it first | 51 | 37 | 1 | 10 | 3 | 77 | 72.5% | 46.3% | 3 |
| Transferred cosine cutoff | 0 | 0 | 0 | 0 | 0 | 128 | — | 0% | 0 |
| Transferred gap cutoff | 7 | 7 | 0 | 0 | 0 | 121 | 100% | 8.8% | 1 |
| Native `AnswerPolicy {}` | 71 | 64 | 0 | 6 | 1 | 57 | 90.1% | 80.0% | 18 |

The [two transferred cutoffs](../recall-benchmark.md#replay-the-transferred-cutoffs)
use the leading vector's score or the gap to the second vector, separately.
The native check considers the proposed note's own cosine, the best
alternative and evidence in the text. Its `Weak` decision accounted
for all six wrong targets and four withheld correct ones. It also
withheld five correct winners as `Ambiguous` and one as `MissingValue`.

A code or a unit of time can match the wrong fact. For `d2956669`, the
question asks about an intermission. The note says that captions lag
by two seconds. For `f4280cbc`, the reader wants the number of boxes
delivered; the note gives six pairs **per box**. Neither should have
been shown. On the scope miss `b2c85767`, the result was about rainwater
instead of wet umbrellas. It came from the permitted collection.

**Calibrate this rule for the embedding space and the question mix.**
With document-only LSA the same rule showed 57 answers: 16 correct,
25 wrong targets and 16 false returns, for 28.1% precision. The
thresholds are defaults for an opt-in decision, never a probability
that the text supports an answer.

## Which note ranks first?

Cells show **first / top five** on the 80 positives. `Auto` starts from
RRF 1:6. The last column counts correct answers shown after the native
check. A language arrow runs from the question to the target note.

| Group | Questions | BM25 | Cosine | Default RRF | RRF 1:6 | 0.11 Auto | 0.12 Auto | Shown correctly |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Correction | 8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 8 |
| Decision | 12 | 8/12 | 12/12 | 11/12 | 12/12 | 12/12 | 11/12 | 9 |
| English → French | 12 | 1/1 | 11/11 | 1/1 | 11/11 | 11/11 | 11/11 | 8 |
| French → English | 12 | 2/2 | 11/12 | 2/3 | 11/12 | 11/12 | 11/12 | 10 |
| Historical | 8 | 3/8 | 8/8 | 7/8 | 8/8 | 8/8 | 8/8 | 7 |
| Identifier | 12 | 11/12 | 8/12 | 12/12 | 8/12 | 12/12 | 12/12 | 11 |
| Paraphrase | 16 | 8/10 | 13/16 | 8/16 | 13/16 | 13/16 | 13/16 | 11 |
| **All** | **80** | **41/53** | **71/79** | **49/60** | **71/79** | **75/79** | **74/79** | **64** |

RRF 1:2 scored 66/79 and relative 1:4 scored 70/78. The new `Auto`
gained four firsts and lost one against either cosine or RRF 1:6.
Against default RRF, it gained 27 and lost two. Compared with 0.11
`Auto`, it lost one and gained none. The top-five success set stayed
the same as 0.11.

The loss was `d4a36d4c`: “Pourquoi a-t-on abandonné les écuelles
métalliques chez les seniors ?” The question asks why the metal bowls
were dropped. The word *abandonné* triggered an `Earlier` preference.
A note about damp leashes displaced the answer explaining that metal
woke the older dogs. Assessment withheld the new winner. The
[preference rules](../../tallyho/evidence.blood) stayed frozen after
this result.

## Which exchange answers the question?

The [conversation fixture](../../tests/recall/conversations-012.json)
contains 24 sources, 167 exchanges and 96 distinct judged replies.
The [length control](../passage-benchmark.md) adds 64 exchanges per
source, bringing the total to 1,703. It repeats the same questions.
Each branch selects up to 12 sources; the final page holds five.
All entries below count successes **at the first source** out of 96.

- **Source** counts a correct conversation, regardless of citation.
- **Reply** requires the judged message in the primary passage.
- **Second** accepts either of the first source's two matched passages.
- **Adjacent** accepts the primary passage or its neighboring context.

| Method | Short source | Reply | Second | Adjacent | Long source | Reply | Second | Adjacent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 56 | 43 | 48 | 46 | 53 | 40 | 43 | 40 |
| BM25 + 0.11 Auto | 56 | 43 | 48 | 47 | 53 | 40 | 43 | 40 |
| BM25 + 0.12 Auto | 56 | 45 | 48 | 48 | 53 | 41 | 43 | 41 |
| LSA cosine | 24 | 16 | 22 | 21 | 9 | 5 | 6 | 5 |
| LSA RRF 1:6 + 0.12 Auto | 33 | 27 | 31 | 30 | 23 | 20 | 20 | 20 |
| Pretrained cosine | 91 | 69 | 79 | 74 | 91 | 69 | 79 | 69 |
| Default RRF | 69 | 52 | 60 | 56 | 66 | 51 | 59 | 51 |
| RRF 1:2 | 89 | 68 | 77 | 73 | 87 | 67 | 76 | 67 |
| Relative 1:4 | 91 | 69 | 79 | 74 | 91 | 69 | 79 | 69 |
| RRF 1:6 | 91 | 69 | 79 | 74 | 91 | 69 | 79 | 69 |
| RRF 1:6 + 0.11 Auto | 91 | 69 | 79 | 77 | 91 | 68 | 79 | 68 |
| **RRF 1:6 + 0.12 Auto** | **91** | **73** | **79** | **77** | **91** | **73** | **79** | **73** |

The new preference put four more correct replies first on the short
histories and five more on the long ones, with no losses at either
length. All of these replies were already available with the second
citation. The set covered with two matches stayed unchanged. Across
five sources, the primary passage contained the target 76 times at
each length, up from 72 short and 71 long. With second matches, those
counts rose to 83 and 82. The correct source appeared somewhere on the
page 96 and 95 times respectively.

Each group has 16 questions. The first two columns compare primary
reply counts, short / long. The remaining counts are the same at both
lengths for 0.12 `Auto` with pretrained vectors.

| Group | 0.11 reply | 0.12 reply | Second | Source |
| --- | ---: | ---: | ---: | ---: |
| Correction | 9/9 | 12/12 | 13 | 16 |
| Decision | 6/6 | 7/7 | 8 | 15 |
| Historical | 13/12 | 13/13 | 15 | 16 |
| Cross-language | 11/11 | 11/11 | 13 | 13 |
| Identifier | 16/16 | 16/16 | 16 | 16 |
| Paraphrase | 14/14 | 14/14 | 14 | 15 |

The gains at both lengths were `q103`, `q104`, `q177` and `q181`.
For example, `q103` asks for the actual reach of a hose. The preferred
reply corrects the earlier claim and gives the raspberry canes as the
limit. `q133` was the extra recovery on long histories. Decisions
remain difficult: in 15 of 16 cases the right conversation came first,
but even with a second citation only eight showed the judged reply.

Lexical `Auto` gained two short and one long reply with no losses.
LSA `Auto` changed no first-reply successes. With pretrained vectors,
indexing each conversation as one document put the right source first
92 times short and 66 long. That layout has no exchange citation.
Passages cost space: the short index grew from 208,650 to 1,148,262
bytes and the long one from 372,437 to 11,396,565 bytes.

## Public retrieval

With pretrained embeddings, **relative fusion 1:4** improved mean
nDCG@10 over default RRF by **0.0178 on FiQA** and **0.0060 on
SciDocs**. It also improved on cosine alone. The gains were uneven.
On SciDocs, more questions got worse than better against default RRF.
A smaller number of larger improvements raised the mean.

We used the complete [BEIR test splits](retrieval-012-plan.md#freeze-and-inputs).
FiQA has 57,638 documents and 1,706 positive judgments. The 38 blank
documents include one positive. We kept them all. For 55 questions
a document has the same number as the question; these numbers belong
to separate namespaces. SciDocs has 25,657 documents and 29,928
judgments, including 4,928 positives. Both sets have incomplete
judgments. They cannot establish when to withhold an answer.

Each branch returned at most 100 results. Each cell gives **mean
nDCG@10 / mean Recall@100 / questions with a positive first**. nDCG
uses linear gains and discounts rank *r* by `1 / log2(r + 1)`.
Recall is the share of a question's positives found in the first
100. Every question counted. LSA used 2,048 evenly spaced documents
per collection. The rows below the LSA comparisons use pretrained
vectors.

| Method | FiQA, 648 questions | SciDocs, 1,000 questions |
| --- | ---: | ---: |
| BM25 | 0.2373 / 0.5090 / 145 | 0.1510 / 0.3478 / 187 |
| LSA cosine | 0.0078 / 0.0636 / 3 | 0.0174 / 0.1039 / 14 |
| LSA default RRF | 0.1205 / 0.4572 / 45 | 0.0802 / 0.3180 / 75 |
| LSA relative 1:4 | 0.0138 / 0.3972 / 6 | 0.0251 / 0.2694 / 22 |
| Pretrained cosine | 0.3321 / 0.6771 / 206 | 0.1791 / 0.4159 / 208 |
| Default RRF | 0.3362 / 0.6686 / 202 | 0.1825 / 0.4189 / 203 |
| RRF 1:2 | 0.3496 / 0.6825 / 215 | 0.1881 / 0.4247 / 213 |
| **Relative 1:4** | **0.3539 / 0.6804 / 223** | **0.1885 / 0.4249 / 222** |
| RRF 1:6 | 0.3417 / 0.6836 / 206 | 0.1835 / 0.4229 / 208 |
| RRF 1:6 + Auto | 0.3417 / 0.6836 / 206 | 0.1833 / 0.4229 / 206 |

These settings were available in **both** versions. With pretrained
vectors, `Auto` changed the winning ID once in each collection between
versions. Neither change affected success at rank one or nDCG@10.
Compared with plain RRF 1:6, both versions of `Auto` lost two firsts
on SciDocs and gained none.

For FiQA, RRF 1:6 recovered the largest share of positives at 100.
On SciDocs the nDCG@10 gap between relative fusion and RRF 1:2
was just 0.0004. With LSA, BM25 alone beat every fusion setting.

### Changes by question

Each comparison starts from the named method and switches to relative
1:4 with pretrained vectors. We counted ties within `1e-14` for
nDCG@10. The last two columns count questions that gained or lost a
positive in first place.

| Collection | Starting method | Better / tied / worse | Mean change | Gained | Lost |
| --- | --- | ---: | ---: | ---: | ---: |
| FiQA | Default RRF | 176 / 302 / 170 | +0.0178 | 58 | 37 |
| | Cosine | 146 / 432 / 70 | +0.0218 | 29 | 12 |
| | RRF 1:2 | 139 / 422 / 87 | +0.0043 | 22 | 14 |
| | RRF 1:6 | 133 / 447 / 68 | +0.0122 | 29 | 12 |
| SciDocs | Default RRF | 243 / 486 / 271 | +0.0060 | 48 | 29 |
| | Cosine | 239 / 604 / 157 | +0.0094 | 32 | 18 |
| | RRF 1:2 | 215 / 627 / 158 | +0.0004 | 24 | 15 |
| | RRF 1:6 | 223 / 637 / 140 | +0.0050 | 32 | 18 |

As a sensitivity check, we resampled questions with replacement
10,000 times within each collection, keeping the scores paired.
Against default RRF the middle 95% of the mean changes ran from
+0.0025 to +0.0334 on FiQA and +0.0001 to +0.0118 on SciDocs.
Against cosine the ranges were +0.0146 to +0.0291 and +0.0058 to
+0.0129. This additional check uses Python `Random(1009).choices`
on the differences in export order, resetting the seed per comparison,
and sorted samples 250 and 9,750, counting from one. The ranges describe
variation across these questions. They do not account for related
topics, missing judgments or differences between embedding models.

### Public checks and costs

We checked the two exports against every title, document body, test
question and judgment in the archives, including 25,000 zero grades in
SciDocs. No test question was excluded. The candidate's independent
cosine check scored **63,006,424 query/document pairs** and reproduced
all 1,648 ordered top-100 pages. The largest absolute error on 164,800
returned scores was below `4e-15`.

We also compared each pair of raw reports directly. For every question,
the lexical and vector lists (IDs and scores) and the other fusion
orders outside `Auto` matched exactly. The `without_preference_sha256`
fields in the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-012.json) cover these comparisons.
The ordinary ranking fingerprints include the preference. All LSA and
pretrained runs projected every question and skipped no preferences.

The optional encoder spent 1,647 s on FiQA documents and 8.7 s on
its questions, and 1,706 s and 33.8 s respectively on SciDocs, excluding
startup. The resulting indexes with text and F32 vectors occupied
424,394,502 and 198,260,610 bytes. Search timers exclude encoding
and indexing.

On the fictional notes, the frozen candidate's search p50 was
133 µs for RRF 1:6 and 148 µs with `Auto` and assessment. The second
timer includes both preference and assessment.

The [packed cosine implementation](../../tallyho/packed_cosine.blood)
in `9ba5b01` reads eligible fixed-width F32 and F64 columns in place.
It validates the header and magnitudes, keeps the original order of
operations and falls back to full decoding for other rows. Median
vector-only search time on FiQA fell from 139.50 to 90.84 ms, and
on SciDocs from 81.28 to 42.69 ms. These medians average the two
middle observations over questions in one process per build on a
shared host. The verifier uses the lower middle observation for p50.
On the short conversation input the overall process took longer,
1.41 s versus 1.13 s, even as the vector search itself got faster.

The final build's medians were 91.58 ms on FiQA and 45.86 ms on
SciDocs. Other results varied more. For example, on long histories
the median passage vector search took 5.52 ms in the frozen build,
1.50 ms in the first packed build and 8.74 ms in the final replay.
These runs check identical results under different loads. They do
not establish a speedup for every input.

## Reproduce the comparison

1. Build the [native benchmark](../benchmark.md#prepare-the-workspace)
   from local `8452811` and `98f717d`. The former uses the signed 0.11
   engine `57146fa` with two benchmark limits raised to 60,000 documents
   and 448 MiB of JSON. The latter is the frozen 0.12 candidate. Both
   ran as static musl programs built for a generic x86-64 CPU with
   Blood 0.0.23, optimization 3 and LTO off. In both guides below,
   substitute `"$bench/bin/bench-static"` for `./bench-th`. The
   binaries contain no model.
2. Follow the [document guide](../recall-benchmark.md) for
   `tests/recall/notes-012.json` and the `fiqa` and `scidocs` exports.
   Follow the [conversation guide](../passage-benchmark.md) for
   `conversations-012` and `conversations-012-long`. Export once. Use
   identical bytes for both engines. Run `lexical`, `lsa` and `768 F32`
   on the encoded fictional inputs. On public inputs use the plain export
   for the first two runs and the encoded copy for the third.
3. For the pretrained comparison use the [offline encoder](../../tests/recall/encode.py)
   with [these prompts and checkpoint](recall.md#cost-and-reproducibility),
   LiteRT-LM 0.20.1 and Intel driver 1.38.0. The archive digests are in
   the [plan](retrieval-012-plan.md#freeze-and-inputs). Compare the
   [coordinate hashes](retrieval-012-candidate.md#frozen-inputs), since
   elapsed times change the encoded JSON digest. We pinned the public
   coordinates separately, after encoding and before scoring them.
4. Check each report with the corresponding version of
   [`report.py`](../../tests/recall/report.py) or
   [`passages.py`](../../tests/recall/passages.py). Use `--check-cosine`
   for pretrained documents and `--reference-th` with a separate 0.11
   CLI for the [passage score check](../passage-benchmark.md#check-the-source-scores).
   Use Python 3.12 or later for the optional arithmetic checks.
   The JSON includes executable and checker hashes, metric breakdowns,
   paired outcomes and operating costs. Its `011` and `012` entries
   describe the frozen runs. Timings came from a shared host. For
   paired search measurements, see
   [fixed snapshots](performance-012.md#search-on-a-fixed-snapshot).

### What the checks cover

The note audit recomputed all 3,584 eligible cosines. Both engines
returned the same ordered vector pages as the independent calculation.
For each version the passage checker computed 18,336 cosines on short
histories and 165,792 on long ones. It used the older CLI for lexical
scores, verified the primary and secondary citations, and checked
source scores to absolute error below `1e-12`. It did not independently
label the quality of the preferences.

On the 75 answerable questions about the
[earlier notes](../../tests/recall/notes-blind.json),
`Auto` improved from 68 to 70 firsts, and on the 54 answerable
[memory questions](../../tests/recall/memory.json) from 47 to 48.
That count includes both splits. For each answerable question, check
whether the first `evidence` ID in the raw report is a target. Both
builds got 17 of 18 development questions right. On the 36 test
questions, the default split in `report.py`, successes rose from
30 to 31. On the 60 earlier
[conversation questions](../../tests/recall/conversations-blind.json),
`Auto` put the answering exchange first 57 times, up from 52. With a
second citation both versions showed all 60 answers. We kept these
development counts separate from the new results.

### Changes after the freeze

We kept the [signed candidate](retrieval-012-candidate.md) as the
source of the quality results. After that freeze we optimized packed
cosines and single-precision term unions. We also [corrected a clock
comparison](../../tallyho/answer_tests.blood). The question “What
time after 7:30 for TR-21?” could pass the answer check on a note
saying only “TR-21: 07:30.” Both versions of the hour now count as
the same time. On native x86-64 and emulated ARM64 the check returned
`MissingValue` for either spelling of the echo and `Show` for `07:31`.

We replayed all 15 combinations of dataset and retrieval mode on
each of three later builds: packed cosine (`9ba5b01`), packed term
unions (`837bb6e`) and the final clock correction (`9930fc1`).
All 45 reports matched the frozen candidate after dropping timing
fields. That includes all scores, rankings, answer decisions and
citations. The new clock test changed the result on its own example;
none of the study's results changed. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-012.json)
give a fingerprint and separate timings for each comparison.

Applications using `Auto` should also check their [evidence size
limits](../compatibility.md). The new wording can trigger a read of
the second hit even when the requested page holds one result. In a
separate test, an oversized second field caused a ranking error.
An oversized field needed only to assess an already ranked answer
led to `TooLong` with the page intact.
