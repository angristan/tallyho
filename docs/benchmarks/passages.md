# Finding the answering exchange in a long conversation

On 16 held-out questions, a single embedding per long conversation
ranked the right conversation first **14 times**. Embedding the
exchanges separately raised that to **16**. The first matching exchange
contained the labeled answer **12 times**. Showing a second match from
the same conversation raised coverage to **14**.

For explicit search, start with [passage cosine](../conversations.md)
and show the source and a second match. Preserve the original messages
so the reader can check what happened next. One high-scoring proposal
contradicted the final decision. These tests give no basis for treating
a retrieved passage as a confirmed fact.

[Replay the benchmarks](../passage-benchmark.md) or inspect the
[measurements and input hashes](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/passages.json).

## Conversation rank and answer coverage

The [development fixture](../../tests/recall/passages.json) has 12
fictional conversations, 104 exchanges and 24 questions. The separate
[held-out fixture](../../tests/recall/passages-heldout.json) has eight
conversations, 64 exchanges and 16 questions. We added the second-match
option after examining development errors. The held-out labels were
fixed before scoring that collection.

The long versions interleave 64 unrelated exchanges per conversation.
They stretch the development histories to 7,485–8,610 UTF-8 bytes
and the held-out histories to 7,541–7,765. They reuse the same 40
questions. Each question has a single labeled assistant reply. Every
question is answerable; this study cannot measure false positives on
requests with no answer. With only eight held-out sources, even five
uniformly random distinct choices include the right source 62.5% of
the time.

Each cell gives **Hit@1 / Hit@5 counts**, by conversation rank. Whole
and grouped measure whether the right conversation appeared. Answer
also requires the labeled reply in its primary passage. The last two
columns give credit separately for the next best matching passage or an
immediate neighbor of the primary passage. Each source gets one rank.

| 512 I8 cosine | Questions | Whole | Grouped | Answer | With second | With neighbors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 24 | 23 / 24 | 24 / 24 | 21 / 21 | 24 / 24 | 22 / 22 |
| Development, long | 24 | 16 / 22 | 24 / 24 | 21 / 21 | 24 / 24 | 21 / 21 |
| Held out | 16 | 16 / 16 | 16 / 16 | 12 / 12 | 14 / 14 | 13 / 13 |
| Held out, long | 16 | 14 / 16 | 16 / 16 | 12 / 12 | 14 / 14 | 12 / 12 |

Once the right conversation is first, a larger page of conversations
cannot rescue a bad passage choice. On development, all three missed
replies ranked second within their conversation. The four held-out
misses ranked second, second, third and fourth. Adding unrelated text
also pushed some adjacent evidence outside the immediate context window.

### What went wrong

For both lengths of the held-out set, the primary passage answered
all four paraphrases and all four French–English questions. It answered
two of four identifiers and two of four decisions.

| Question | What the first match contained | Where the answer ranked in that source |
| --- | --- | ---: |
| `q01` | A clock stand in HBR-71D. The question concerned the clock in HBR-71C. | 2 |
| `q02` | The proposed net loft. The group eventually booked the covered slipway. | 2 |
| `q08` | The glaze sample GL-408G. The question asked about the clay for GL-480B. | 3 |
| `q11` | A suggested book return under the porch. The group chose the courtyard under a chestnut tree. | 4 |

For `q11` the proposal scored **0.840** and the decision **0.686**.
A higher minimum cosine could hide the answer and keep the proposal.
The [earlier abstention tests](recall.md#searching-sources-and-deciding-what-to-remember)
also found that similarity was a poor test of whether a claim was current.

After inspecting the misses we tried a [literal identifier check](../passage-benchmark.md#read-the-report).
When a question contained just one code, a phrase search had to identify
a single conversation and its winning passage had to contain that exact
string. Otherwise we kept the cosine result. All six development and
four held-out codes passed and led to the right exchange. This raised
held-out primary answers from 12 to 14 and coverage with a second match
from 14 to 15. This rule was chosen after seeing those errors. It needs
fresh tests with repeated codes, ambiguous strings and misspellings
before an application relies on it.

## Which ranking to use

Both layouts use the same analyzer and query vectors. LSA trains on
the passage texts of each collection. The hybrid runs fuse source ranks
with reciprocal rank fusion (RRF). Equal weights use a rank constant
of 60. The vector-heavy run changes both the constant to 1 and the
vector weight to 2, keeping lexical weight 1.

| Long histories | Method | Whole | Grouped | Answer | With second |
| --- | --- | ---: | ---: | ---: | ---: |
| Development (24) | BM25 | 18 / 20 | 16 / 17 | 9 / 9 | 12 / 13 |
| | LSA | 2 / 13 | 3 / 12 | 1 / 4 | 1 / 5 |
| | 512 I8 cosine | 16 / 22 | 24 / 24 | 21 / 21 | 24 / 24 |
| | Equal RRF | 19 / 21 | 16 / 22 | 13 / 19 | 16 / 22 |
| | Vector-heavy RRF | 16 / 23 | 22 / 24 | 19 / 21 | 22 / 24 |
| Held out (16) | BM25 | 10 / 14 | 9 / 13 | 4 / 4 | 6 / 6 |
| | LSA | 2 / 14 | 3 / 12 | 0 / 1 | 1 / 3 |
| | 512 I8 cosine | 14 / 16 | 16 / 16 | 12 / 12 | 14 / 14 |
| | Equal RRF | 11 / 16 | 11 / 16 | 7 / 12 | 9 / 14 |
| | Vector-heavy RRF | 14 / 16 | 16 / 16 | 12 / 12 | 14 / 14 |

Splitting alone did little for BM25 on these questions. Both sets
favored neural passage ranking over equal-weight fusion. The advantage
of neural ranking depends on the task: the [public collection
results](recall.md#what-should-rank-first) favored different mixtures.

### Storage and query cost

Every format below selected the right source first for every question
in the grouped runs. The table shows primary answer counts and the
combined size of segments and `CURRENT` for each long passage index.
The encoder emitted 768 binary32 coordinates. The F64 control widens
those same coordinates. Dimension reduction keeps a prefix and cosine
normalizes it. I8 uses one scale per vector.

| Stored coordinates | Development answers / 24 | Bytes, 872 passages | Held-out answers / 16 | Bytes, 576 passages |
| --- | ---: | ---: | ---: | ---: |
| 768 F64 | 21 | 11,219,984 | 11 | 7,440,674 |
| 768 F32 | 21 | 5,862,416 | 11 | 3,901,730 |
| 768 I8 | 21 | 1,858,192 | 11 | 1,256,738 |
| 512 I8 | 21 | 1,411,728 | 12 | 961,826 |
| 256 I8 | 21 | 965,264 | 12 | 666,914 |

The 512 I8 whole-conversation indexes took 156,349 and 113,100 bytes.
Indexing each exchange cost about nine times as much on the long
development set. The 256 I8 result merits testing at tighter budgets.
A one-question difference does little to distinguish representation
quality. Retain the full output if the application needs it later.

Median exact 512 I8 query time, in milliseconds, with an open reader:

| Histories | Whole | Primary passage only | Passage, second match and neighbors |
| --- | ---: | ---: | ---: |
| Development | 0.055 | 0.191 | 0.217 |
| Development, long | 0.224 | 1.474 | 1.501 |
| Held out | 0.148 | 0.253 | 0.294 |
| Held out, long | 0.259 | 1.212 | 1.247 |

Each question ran once per variant. Both layouts return the winning
text. The passage runs alternate which evidence setting runs first.
These short timings exclude model inference. Starting and warming
the encoder took 197–229 ms. Median warm query inference was
11.1–11.8 ms across the four exports. Encoding the 12 whole documents
and 872 passages of the long development export took 13.24 s together.
The smaller coordinate prefixes save storage and scoring work after
inference.

## Grouped search at scale

The small fixtures tell us little about HNSW recall. All whole-document
graphs and both 64-passage graph runs returned every vector as a
candidate. On the 576-passage fixture, both hybrid methods requested
a 12-source window from only eight sources. They fell back to an
exhaustive scan for all 16 questions at both breadths, 64 fallbacks in
total. The 248 partial graph rankings that avoided fallback matched the
exhaustive primary and second selections on the judged fixtures.

The [scale workload](../passage-benchmark.md#measure-grouped-search-at-scale)
uses artificial clustered 256-dimensional vectors, 16 exchanges per
conversation, I8 storage and a quantized graph with reranking. Each
of 100 queries requests ten conversations plus a neighbor on each side.
The reference is exhaustive cosine on those same stored vectors.
Overlap counts the same source and primary ordinal anywhere in the
top ten. Source-only counts were identical. First counts queries with
the same first result. Worst gives the fewest shared hits on a query.

| Passages | Method | Median ms | p95 ms | Overlap / 1,000 | First / 100 | Worst / 10 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 32,000 | Exact | 30.719 | 30.961 | 1,000 | 100 | 10 |
| | `ef=100` | 0.759 | 1.039 | 932 | 92 | 0 |
| | `ef=500` | 1.740 | 2.280 | 984 | 97 | 8 |
| | `ef=1000` | 4.049 | 4.516 | 989 | 99 | 9 |
| 80,000 | Exact | 76.534 | 77.166 | 1,000 | 100 | 10 |
| | `ef=100` | 1.097 | 1.513 | 889 | 91 | 0 |
| | `ef=500` | 2.222 | 2.841 | 978 | 98 | 8 |
| | `ef=1000` | 3.242 | 3.858 | 984 | 98 | 8 |

At 80,000 passages `ef=100` missed **all ten** exact results on five
queries. `ef=500` is a better starting point for this workload. None of
the unfiltered queries fell back. Restricting a separate query to ordinal
zero forced exact fallback at `ef=10`. It took 7.08 ms at 80,000 passages,
close to the directly filtered exact search at 7.04 ms.

For the first 16 queries we also requested the second match. Tallyho
rescores the eligible vectors of the shortlisted sources. With `ef=500`
it recovered both matches in 155/160 slots at 32,000 passages and 156/160
at 80,000. Every primary shared with exact search had the right runner-up.
Median paired search took 1.75 and 2.45 ms, respectively. A shared
first result does not guarantee that the evidence answers the question.

### Opening, editing and refreshing

These are the 0.5 timings. For the incremental reader and graph in 0.6,
see [refreshing one exchange](portable.md#refreshing-one-exchange).

| Operation | 32,000 passages | 80,000 passages |
| --- | ---: | ---: |
| Index bytes | 29,268,769 | 73,327,512 |
| Graph bytes | 12,344,296 | 31,369,679 |
| Generate vectors and build index | 0.590 s | 1.942 s |
| Build graph | 2.377 s | 11.712 s |
| Open index | 29.26 ms | 77.97 ms |
| Common term, ten grouped hits | 2.71 ms | 6.32 ms |
| Unique project number | 0.56 ms | 1.38 ms |
| Edit one exchange, fresh snapshot | 76.34 ms | 150.31 ms |
| Check unchanged source, fresh snapshot | 40.93 ms | 106.30 ms |
| Check unchanged source, retained reader | 0.065 ms | 0.066 ms |
| Restore exchange, retained reader | 7.00 ms | 7.19 ms |
| Reload retained reader after publication | 36.99 ms | 107.99 ms |
| Load graph file | 76.60 ms | 299.25 ms |
| Sync graph with reopened index | 113.17 ms | 285.40 ms |
| Save refreshed graph | 30.65 ms | 147.03 ms |

Each edit required one new vector and reused 15. Reuse an open reader
for unchanged checks. Publishing a change still leaves a separate reload
cost. Graph synchronization checked all 80,000 live rows even though just
one changed. Keep graph maintenance off the interactive query path.

Edit times varied more than search times on this shared host. At
80,000 passages the three fresh edits took 148–219 ms. Restoring the
exchange with a retained reader took 6–44 ms, before the next reload.
The [per-trial values](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/passages.json) include both measurements.

## Reproduction and limits

The engine and benchmark sources are at local Tallyho revision
`f078c71bd4b12ca7be7154bbafa215aae09e494a`.
The [native Blood driver](../../bench/passages.blood) and
[scale workload](../../bench/passage_scale.blood) ran on a shared Linux
x86-64 host with an Intel Core Ultra 7 356H, Blood 0.0.19 (`f147a5ac`)
and `--release --opt 3`. The [offline bridge](../../tests/recall/encode.py)
used the [same NPU model, prompts and runtime](recall.md#cost-and-reproducibility)
with empty titles and `CHUNK_AND_AVERAGE` for overflow. The
[JSON summary](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/passages.json) records the model revision, hashes, per-run
counts and times. The vector digest covers the concatenated hexadecimal
strings, documents first and then questions, without separators.

A separate calculation checked the exported texts, BM25 and pretrained
cosines, grouping, fusion, citation IDs and counts across 36 reports.
It recomputed 241,472 similarities and matched 4,552 exact orders.
The largest checked score difference was below `3.1e-15`. The LSA
controls were checked for replay, citations and counts; the independent
calculation did not retrain LSA.

Scale timings are medians of three runs, using nearest-rank percentiles
within each run. Each run used the same deterministic probes and order:
exact, then `ef=100`, `500` and `1000`. An independent exhaustive replay
checked 3,202,000 and 8,005,000 similarities per run, including the
filtered query. All three runs reproduced the same rankings and overlap
counts. Measure on your own distribution and filters before choosing
a graph size or latency budget.
