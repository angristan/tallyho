# Which source and which exchange should come first?

**Relative fusion with lexical and vector weights of 1:4** improved
mean nDCG@10 over default reciprocal rank fusion (RRF) by .0614 on
ArguAna and .0045 on NFCorpus. On ArguAna, cosine alone came within
.0007 of relative fusion. On NFCorpus, RRF 1:6 scored below the
default. Test the choice on your own questions before changing defaults.

For conversations, **return the second matching exchange**. On 60 new
questions, exhaustive cosine found the right conversation first 60 times
and the right exchange first 53 times. Showing the runner-up covered all 60,
even after adding 1,280 unrelated exchanges. The optional preference for
codes and decisions corrected two first answers and spoiled three.

The [evaluation plan](retrieval-010-plan.md) fixed the comparisons and
weights before scoring. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/retrieval-010.json) include paired
outcomes, per-group results, graph controls and input and ranking hashes.
All notes, conversations and session histories were fictional.

## Public retrieval

Each cell gives **nDCG@10 / Recall@100**. The first rewards relevant
documents near the top using linear gains. The second averages the
fraction of each question's relevant documents found in the first 100.
Each branch contributes up to 100 hits. All pretrained searches in this
table use exhaustive cosine on 768 binary32 coordinates.

| Ranking | NFCorpus, 323 | ArguAna, 1,401 reachable | ArguAna, all 1,406 |
| --- | ---: | ---: | ---: |
| BM25 | .3062 / .2360 | .4661 / .9493 | .4644 / .9459 |
| Local LSA cosine | .1039 / .1621 | .1252 / .6046 | .1247 / .6024 |
| Pretrained cosine | .3552 / .3399 | .6424 / .9943 | .6401 / .9908 |
| Default RRF | .3640 / .3400 | .5817 / .9950 | .5796 / .9915 |
| RRF 1:2 | .3647 / .3471 | .6380 / .9943 | .6357 / .9908 |
| Relative 1:4 | **.3685 / .3474** | **.6431 / .9950** | **.6408 / .9915** |
| RRF 1:6 | .3611 / .3469 | .6416 / .9950 | .6394 / .9915 |
| RRF 1:6 with preferences | .3611 / .3469 | .6358 / .9950 | .6336 / .9915 |

The weights are lexical:vector. [Default RRF](../hybrid.md#ranking-and-filters)
uses equal weights and constant 60. The two weighted RRF variants use
constant 1. Relative fusion scales each branch's raw scores to its own
minimum and maximum, giving a flat window full weight. The comparison
changes both the rule and the weights. It cannot isolate the effect of
normalization alone.

### How often did the order improve?

For each question, compare the two nDCG@10 values. A tie means the same
quality to within `1e-14`; the lists can still differ. The last column
gives the middle 95% of bootstrapped mean differences, an exploratory
check on sensitivity to the question sample.

| Relative 1:4 compared with | Better | Tied | Worse | Mean change | Resampled range |
| --- | ---: | ---: | ---: | ---: | ---: |
| NFCorpus, default RRF | 87 | 141 | 95 | +.0045 | −.0071 to +.0161 |
| NFCorpus, cosine | 102 | 168 | 53 | +.0132 | +.0076 to +.0195 |
| ArguAna, default RRF | 444 | 726 | 231 | +.0614 | +.0504 to +.0725 |
| ArguAna, cosine | 222 | 935 | 244 | +.0007 | −.0068 to +.0080 |

On NFCorpus, the gains outweighed more numerous losses. Default RRF
actually put a relevant document first more often: 158 versus 156.
On reachable ArguAna questions, relative fusion moved a correct result
into first place 137 times and displaced one 58 times (569 versus 490).
Cosine placed 570 first. Adding automatic preferences to RRF 1:6 on
ArguAna helped 19 first results and hurt 41, including eight losses on
literal promotions. An argument mentioning a code or an earlier proposal
need not be the counterargument the reader wants.

The [NFCorpus archive](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/nfcorpus.zip)
contains 3,633 documents and 12,334 test judgments. We removed one repeated
question from development, leaving 323 development questions with no
verbatim overlap with test. The two splits share the corpus. The 16-dimensional
[LSA control](../lsa.md) fit at most 2,048 documents without using questions.
It could not project 34 NFCorpus test questions and 33 development
questions. These count as misses.

The [ArguAna archive](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/arguana.zip)
has 8,674 documents. Five questions have a single judged target missing
from the archive. They receive zero in the full column. For 1,294 of the
other 1,401, the question's own ID occurs in the corpus. Both branches
excluded that ID before ranking. BM25 kept the first 256 analyzed terms,
dropping 22,122 of 274,362 terms across 260 questions. The longest had
871. The encoder received the full text. Relative fusion scored .6043
on those 260 and .6519 on the other 1,141. The questions differ, so this
comparison cannot measure the cost of truncation.

## Bilingual notes and unanswered questions

The [notes](../../tests/recall/notes-blind.json) form three scopes of
32 sources. For the 75 answerable questions, the numbers below count
the intended source **first / in the top five**. The language on the
left is the question's language. `Auto` adds [evidence preferences](../hybrid.md#prefer-a-code-or-decision)
to RRF 1:6.

| Group | Questions | BM25 | Default RRF | Cosine | Relative 1:4 | RRF 1:6 | With Auto |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| English → French | 12 | 0 / 2 | 2 / 3 | 11 / 12 | 11 / 12 | 11 / 12 | 11 / 12 |
| French → English | 12 | 1 / 3 | 2 / 3 | 11 / 12 | 10 / 12 | 11 / 12 | 11 / 12 |
| Identifier | 12 | 9 / 12 | 10 / 12 | 11 / 12 | 11 / 12 | 11 / 12 | 11 / 12 |
| Paraphrase | 15 | 6 / 10 | 10 / 14 | 15 / 15 | 15 / 15 | 15 / 15 | 15 / 15 |
| Current decision | 6 | 2 / 6 | 3 / 6 | 5 / 6 | 3 / 6 | 5 / 6 | 6 / 6 |
| Correction | 6 | 2 / 6 | 2 / 6 | 4 / 6 | 3 / 6 | 4 / 6 | 4 / 6 |
| Historical | 12 | 12 / 12 | 12 / 12 | 10 / 12 | 11 / 12 | 10 / 12 | 10 / 12 |
| **Total** | **75** | **32 / 51** | **41 / 56** | **67 / 75** | **64 / 75** | **67 / 75** | **68 / 75** |

Local LSA scored 26 / 44 and RRF 1:2 scored 63 / 75. Against default
RRF, the 1:6 variant with `Auto` gained 29 first places, tied 44 and
lost two. Against 1:6 alone or cosine it gained **one** and lost none.
The gain came from a French decision about weighting curtains. The
other promotion concerned an unanswerable question. A ticket code
`NX/17` matched text about `NX/17+` because `+` ends an identifier.
The note described a hot drink; the question asked about a blanket.

There were also 15 plausible near misses and six questions whose answers
were out of scope. BM25 returned something on 20 of these 21 negatives.
All vector and fusion variants returned something on all 21. Every
returned source passed the scope check.

We [applied two cutoffs](../recall-benchmark.md#replay-the-transferred-cutoffs)
from the [earlier notes](recall.md#searching-sources-and-deciding-what-to-remember)
separately, without refitting. Each rule uses a strict threshold. A gap
requires two hits. The three false returns under each cutoff were all
near misses; only one was accepted by both.

| Cosine rule | Right source | Wrong source on a positive | Returned on a negative | Abstained |
| --- | ---: | ---: | ---: | ---: |
| Always return the first | 67 | 8 | 21 | 0 |
| First score > 0.86742982268012 | 3 | 0 | 3 | 90 |
| First minus second > 0.11822813605538607 | 6 | 0 | 3 | 87 |

These cutoffs discarded most correct answers and still admitted false
ones. A consumer that inserts a result automatically needs a separate
way to decide whether the evidence actually answers the question.

## Conversation rank and the answering message

The [20 conversations](../../tests/recall/conversations-blind.json)
contain 122 exchanges. For the long control we added 64 distractor
exchanges to each conversation, giving 1,402 exchanges. Both lengths
use the same 60 questions. The distractors recur across conversations.
The sets are small and designed: nine of ten identifier distractors
come before the target, and no decision target is among the first
two replies.

Each cell gives **original / long** counts out of 60. Whole ranks one
document per conversation. Grouped ranks sources by their best exchanges.
The remaining columns require the correct first source and the labeled
assistant reply. The last two give separate credit for the primary
plus either the runner-up or immediate neighbors. Each branch has a
12-source window; the page contains up to five sources.

| Ranking | Whole first | Grouped first | Primary answer | With second | With neighbors |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 43 / 46 | 34 / 39 | 25 / 28 | 32 / 37 | 31 / 28 |
| BM25 with Auto | 43 / 46 | 34 / 39 | 26 / 29 | 32 / 37 | 32 / 29 |
| Local LSA | 23 / 4 | 24 / 4 | 13 / 1 | 21 / 3 | 20 / 1 |
| Cosine | 58 / 50 | 60 / 60 | 53 / 53 | 60 / 60 | 59 / 53 |
| Default RRF | 51 / 48 | 45 / 48 | 38 / 41 | 45 / 48 | 44 / 41 |
| RRF 1:2 | 56 / 50 | 60 / 59 | 53 / 52 | 60 / 59 | 59 / 52 |
| Relative 1:4 | 58 / 52 | 60 / 60 | 53 / 53 | 60 / 60 | 59 / 53 |
| RRF 1:6 | 58 / 50 | 60 / 60 | 53 / 53 | 60 / 60 | 59 / 53 |
| RRF 1:6 with Auto | 58 / 51 | 60 / 60 | 52 / 52 | 60 / 60 | 60 / 52 |

At both lengths, cosine and RRF 1:6 got 10/10 identifiers, 10/10
cross-language questions, 9/10 decisions, and 8/10 each for corrections,
history and paraphrases. With `Auto`, one wrong decision and one wrong
historical answer became correct. Two decisions and one historical
answer went the other way. The other 55 outcomes stayed the same.
For BM25 alone, `Auto` repaired one decision and left 59 outcomes unchanged.

- **Helped:** asked about the arrangement for donations, RRF 1:6 found
  an old plan for Friday pickups at the salon. `Current` selected the
  later confirmation of Thursday deliveries to the shelter.
- **Hurt:** asked why residents opposed a metallic bee mural, RRF 1:6
  found their concern about reflected light. `Earlier` chose the
  original design instead. Both messages concerned the same proposal.

With the [second match](../conversations.md#read-the-evidence) the reader
could see both exchanges. Immediate neighbors were less useful once the
intervening text grew. The index cost also grew: the long passage layout
used 9,441,721 bytes versus 323,998 for one vector per conversation,
including stored text and index structures.

## Development and controls

Development scores explain why these rules were candidates. They should
be read separately from the fresh evaluation. These values are nDCG@10.

| Development set | BM25 | Cosine | Default RRF | RRF 1:2 | Relative 1:4 | RRF 1:6 | With Auto |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cranfield, 225 | .3437 | .3889 | .4039 | .4067 | .4087 | .3988 | .3988 |
| SciFact, 300 | .6634 | .8375 | .7598 | .8477 | .8450 | .8416 | .8367 |
| NFCorpus development, 323 | .2675 | .3321 | .3257 | .3391 | .3436 | .3359 | .3359 |

On the [earlier notes](recall.md), `Auto` took RRF 1:6 from 27 to
30 first hits among 36 positives. On the [earlier exchanges](passages.md)
it went from 21 to 23 of 24 and from 11 to 14 of 16 at both lengths.
This replay uses 768 F32 coordinates; the earlier study led with 512 I8.
On two previously studied [synthetic session sets](recall.md#finding-a-specific-session),
it took RRF 1:6 from 36 to 38 of 42 and from 41 to 48 of 48.
The earlier application routing rule also reached 38 and 48. Local
LSA scored 18 and 27, with four missing projections on each set.
These are offline retrieval experiments; fast-resume remains model-free.

### Approximate search and cost

A quantized HNSW graph with fixed `ef=200` and exact reranking recovered
3,200 of 3,230 exhaustive top-ten neighbors on NFCorpus and 14,009 of
14,010 on ArguAna. Relative fusion scored .3661 and .6432 respectively
on reachable queries. The graph walk was exhaustive for 96 notes and
for 122 short exchanges. All 960 top-ten note neighbors matched.

On long conversations the graph supplied **200 initial candidates**
out of 1,402 exchanges per query. Tallyho then [rescored every eligible
exchange](../ann.md#grouped-conversation-search) in the shortlisted
conversations. No query needed a full-scan fallback. The answer counts
held; one five-hit page changed for each of RRF 1:2 and relative fusion.

The following medians in milliseconds describe one static replay on a
shared Linux x86-64 host (Intel Core Ultra 7 356H). Encoding ran separately
on its NPU. Search used a warm reader and excludes inference, index
construction and report formatting.

| Task | Encode query | BM25 | Cosine | Relative 1:4 |
| --- | ---: | ---: | ---: | ---: |
| NFCorpus | 11.52 | 0.143 | 11.438 | 11.675 |
| ArguAna | 23.05 | 16.022 | 28.878 | 46.135 |
| Notes | 11.76 | 0.028 | 0.100 | 0.128 |
| Original exchanges | 11.58 | 0.087 | 0.391 | 0.421 |
| Long exchanges | 11.19 | 0.175 | 3.810 | 3.926 |

### Reproduce and check

1. Follow the [document](../recall-benchmark.md) and
   [conversation](../passage-benchmark.md) instructions. The [exporter](../../tests/ir.py)
   pins all four public archives. Use `lexical`, `lsa`, `768 F32` and,
   for graph controls, `768 F32 200` on identical encoded input bytes.
   The original benchmark used local protocol revision `4cc5c0c`,
   Blood 0.0.23, `--release --opt 3` and the generic CPU baseline.
   Run the Python checks from `d69581f` or later. The original revision
   predates the independent passage score checker.
2. The optional [encoder bridge](../../tests/recall/encode.py) used
   [EmbeddingGemma 2](https://ai.google.dev/gemma/docs/embeddinggemma/model_card_2)
   270M Intel PTL, LiteRT-LM 0.20.1 and Intel driver 1.38.0 offline,
   with the [same prompts and checkpoint](recall.md#cost-and-reproducibility).
   No question labels enter ranking. We cannot establish what public
   examples the model saw in training. Each encoding run records its own
   elapsed times, so it changes the byte-level `input_sha256`. To compare
   vectors across runs, see [the stable hashes](../recall-benchmark.md#compare-inputs-across-runs).
3. [Check document reports](../../tests/recall/report.py) with
   `--check-cosine`. For the two new public sets and notes the checker
   recomputed 13,327,511 eligible cosines. All 1,820 exhaustive orders
   matched exactly. The largest error across 350,944 returned
   exact and graph scores was below `3.5e-15`. No preference was skipped
   on the pretrained runs. For [passage reports](../../tests/recall/passages.py),
   the [score check](../passage-benchmark.md#check-the-source-scores)
   used the 0.9 CLI's lexical windows and independently
   recomputed 93,840 cosines across both lengths and layouts. All 7,200
   primary results across the six base methods matched in source and
   ordinal; the maximum score difference was below `5.2e-13`.
4. The shared methods reproduced 0.9 (`b7e2892`) orders, scores and
   citations. Only the ArguAna control adapted the 0.9 driver: copy
   `bench/recall.blood` from `90f3730` and lift the limits in
   `bench/recall_rank.blood` to 2,048 questions and 8,192 bytes,
   rejecting self-judgments. The engine is unchanged. The adapted
   driver reproduced all 323 original NFCorpus development rankings.
   The static and host-libc builds also agreed on all evaluation rankings.
   After scoring, `77fd193` fixed a rounding error when a positive
   normalized score was smaller than the minimum normal binary64 value.
   The correction retained the frozen weights, cues and selection rules.
   The rebuilt static benchmark reproduced all 50 reports once we removed
   timings: 15 pretrained, 15 LSA, 13 lexical and seven graph runs.
   This includes all five evaluation inputs and both conversation lengths.
5. For the exploratory ranges, use each question's relative-minus-control
   nDCG@10 in export order. For each comparison, start Python's
   `random.Random(1009)`, call `choices(differences, k=len(differences))`
   10,000 times and sort the sample means. Report observations 250 and
   9,750, counting from one. The ranges describe variation across these
   topics. Related questions can make them overly narrow.
