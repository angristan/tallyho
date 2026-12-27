# Pretrained retrieval, compact vectors and when to abstain

On 36 answerable questions about fictional bilingual notes and
messages, EmbeddingGemma 2 retrieved the intended source in the top
five **35 times**, compared with **19** for keyword search. Yet it
ranked the accepted decision first on only **two of seven** decision
questions. Every correct decision was within the first two results.
Showing both sources would let a reader check what happened.

The [replay instructions](../recall-benchmark.md) cover all inputs and
metrics. The [recorded runs](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/recall.json) contain aggregate scores,
input fingerprints, timing summaries and storage measurements. No
private conversations or notes were used.
The [conversation study](passages.md) measures whether the winning
exchange contains the answer, even when the source ranks first.

## What should rank first?

For general text search, try a vector-heavy fusion and measure it on
the target corpus. For bilingual questions, start with cosine. For
known-item search, keep literal identifiers on the lexical path.
These are workload-specific experiments; the library defaults are
unchanged.

| Ranking | Cranfield nDCG@10 | SciFact nDCG@10 | Bilingual Hit@1 / Hit@5 | Sessions Hit@1 / Hit@5 |
| --- | ---: | ---: | ---: | ---: |
| Lexical | .3437 | .6634 | 14 / 19 | 33 / 35 |
| Local LSA cosine | .2221 | .0924 | 8 / 18 | 18 / 24 |
| Pretrained cosine | .3889 | .8375 | 27 / 35 | 36 / 38 |
| Default reciprocal rank fusion | .4039 | .7598 | 16 / 23 | 34 / 35 |
| Vector-heavy fusion | .4067 | .8477 | 24 / 35 | 36 / 38 |
| Keep first lexical hit | .3795 | .7653 | 14 / 35 | 33 / 38 |

The vector searches here are exhaustive. The pretrained rows use all 768
coordinates. The model emits binary32; storing those inputs as `F32`
or `F64` yielded identical vector scores and orders on all five
collections. LSA used a document-only, 16-dimensional fit. It used
every document except on SciFact, where it fit 2,048 of 5,183. That
sampling limit and choice of dimension constrain this baseline.

- Cranfield has 225 queries over 1,400 documents. SciFact has 300
  queries over 5,183 documents. Both use the [pinned judgments and
  grading rules](../relevance.md#check-two-public-collections).
  Their lexical baseline is BM25 on analyzed terms. Different goals
  can favor different settings: on Cranfield default fusion found at
  least one relevant item in the top five for 188 queries, compared
  with 178 for vector-heavy fusion.
- Each [RRF](../hybrid.md#ranking-and-filters) branch contributes
  `weight / (constant + rank)` in a 100-hit window. Default RRF
  uses 60 and equal weights; vector-heavy uses 1 and lexical:vector
  weights 1:2. The latter was explored after seeing initial rankings.
  Treat the public scores as descriptive. They cannot establish
  whether the pretrained model saw these datasets in training.
- In the bilingual test, the target lacked a lexical match on all
  15 cross-language queries. Default RRF found only two of those
  targets in the first five. At constant 60, even a rank-20 hit
  in both lists earns `2/80`, more than a first-place hit in only
  one list (`1/61`). This can promote incidental word matches.
- Protecting the first lexical result fills the remaining slots
  from cosine, then from unused lexical hits, skipping duplicates.
  It preserves a strong first match but also preserves a wrong one.

## Searching sources and deciding what to remember

The [fixture](../../tests/recall/memory.json) contains 81 invented items
in two projects (39 and 42). There are 18 answerable and ten no-answer
development queries, then 36 answerable and 18 no-answer test queries.
Project tags restrict retrieval. The split holds out queries; the
document collection is shared. Each question has one intended source
or none. At this scale Recall@100 can cover the entire project.
At five results, cosine recovered 16 sources the lexical query missed
and kept all 19 lexical successes. At rank one it gained 15 and lost two.

| Test intent | Questions | Lexical first / top five | Pretrained first / top five |
| --- | ---: | ---: | ---: |
| English query, French source | 8 | 0 / 0 | 6 / 7 |
| French query, English source | 7 | 0 / 0 | 6 / 7 |
| Identifier | 7 | 7 / 7 | 7 / 7 |
| Paraphrase | 7 | 4 / 5 | 6 / 7 |
| Accepted decision | 7 | 3 / 7 | 2 / 7 |

For “Which channel did we pick for reporting in from the ridge?”,
the proposal to try channel six scored **.8465**. The instruction to
use channel four scored **.7781**. The two sources were a message and
a separate note. For “What time is the ridge check-in?”, the proposal
still scored **.8041**, although neither source gave a time. Even an
exact project or object identifier can point to a relevant passage
that omits the requested fact.

To simulate automatically supplying one source, choose a strict cutoff
equal to the highest development score on an incorrect top hit,
including hits for unanswerable questions. Test two scores separately:
cosine and the gap between the first two cosines. Apply each cutoff
unchanged to the 54 test queries.

| Rule, 768 dimensions | Correct source | Wrong source | Supplied on a no-answer query | Answerable queries skipped |
| --- | ---: | ---: | ---: | ---: |
| Always take the first | 27 | 9 | 18 | 0 |
| Lexical and cosine agree on first place | 12 | 4 | 4 | 20 |
| Cosine above .867430 | 0 | 0 | 0 | 36 |
| Gap above .118228 | 2 | 0 | 0 | 34 |

The agreement rule was checked after inspecting errors. It supplied
eight incorrect results in 20 attempts. On four decision questions
both methods chose the same source. Only one of those four choices
was correct. For example, both favored the channel six proposal.

The table rounds thresholds for display. The simulation uses strict
`>`; the [engine's `min_cosine`](../hybrid.md#ranking-and-filters) is
inclusive. No wrong returns in two attempts give little evidence of
reliability. Choosing `512 I8` gave three correct returns under its
own gap rule and zero returns under its cosine rule. These thresholds
depend on the corpus, encoder, precision and scope.

For a memory application, retain the original source link, author,
date, project and revision with each passage. Show competing sources
when the record is ambiguous. Explicit confirmation and a link to the
decision that superseded an older one are stronger evidence than a
cosine score. This study measures retrieval of source IDs; it never
generates answers or inserts context into an assistant.

## Finding a specific session

The fast-resume fixture uses 118 synthetic sessions. The lexical
control replays the application's exact and fuzzy clauses, timestamps,
agent tags and directory ID masks. RRF breaks ties by ID. Switching
from timestamp to ID ties changed no lexical order here. Each query
has one credited session, even when a distractor is also plausible.

The initial 42 lookups suggested a simple rule. When the query is a
single ASCII alphanumeric token with at least one letter and digit,
protect the first lexical result and fill from cosine. Otherwise use
cosine. Fall back to the lexical list if the vector list is empty.
This tests the shape of the input, without using relevance labels.
It also treats `3rd` as a code and misses hyphenated tickets.

A separate author wrote 48 more queries using only the documents,
without seeing the original probes or rankings. These use 28 distinct
targets, with 12 queries each for opaque codes, literal phrases,
English intent and French paraphrases. They share the original corpus
and favor unambiguous lookups. The rule was fixed before scoring them.

| Search | First 42: Hit@1 / Hit@5 | MRR@5 | New 48: Hit@1 / Hit@5 | MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 33 / 35 | .810 | 37 / 40 | .797 |
| LSA cosine | 18 / 24 | .475 | 27 / 29 | .571 |
| First lexical, then LSA | 33 / 37 | .813 | 38 / 38 | .792 |
| Pretrained cosine | 36 / 38 | .875 | 41 / 43 | .870 |
| Vector-heavy fusion | 36 / 38 | .881 | 41 / 48 | .905 |
| First lexical, then pretrained | 33 / 38 | .845 | 42 / 48 | .938 |
| Route standalone codes | 38 / 38 | .905 | 48 / 48 | 1.000 |

Lexical search ranked all 12 tickets first; cosine got five.
Cosine ranked all 12 French
paraphrases first; lexical got five. Both ranked all 12 literal
lookups first. The session containing `MNT1050` fell to rank 59 with
cosine. Routing retained every lexical first-place success in both
sets. The four original misses at five appeared at ranks 6, 8, 9 and 9.
Showing ten results recovered all four here. The second set does not
test mixed-language queries, long sessions, repeated incidents or
unanswered questions.

The application body already starts with its title. The primary
encoder concatenated title and body, as in the earlier LSA study.
Encoding the title just once changed routed Hit@1 / Hit@5 from
38 / 38 to **36 / 37** on the first set and left **48 / 48** on the
second. The perfect result is specific to these examples. Production
fast-resume retains its lexical and fuzzy ranking.

## How much precision to keep

These are measured bytes for the whole SciFact typed index, including
text, projected hex tags, segment directories and `CURRENT`. The
lexical-only index took 8,036,683 bytes. Each row uses exhaustive cosine.
Prefix runs truncate both documents and queries before normalization.

| Dimensions / storage | SciFact bytes | SciFact nDCG@10 | Cranfield nDCG@10 | Bilingual Hit@1 | Sessions Hit@1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 768 F64 | 73,908,586 | .8375 | .3889 | 27 | 36 |
| 768 F32 | 41,469,035 | .8375 | .3889 | 27 | 36 |
| 768 I8 | 16,950,719 | .8364 | .3896 | 27 | 36 |
| 512 I8 | 14,155,046 | .8346 | .3905 | 28 | 35 |
| 256 F32 | 19,756,942 | .8161 | .3753 | 27 | 33 |
| 256 I8 | 11,501,350 | .8169 | .3738 | 27 | 33 |
| 128 I8 | 10,174,502 | .7661 | .3185 | 25 | 28 |

Here, reducing coordinate precision cost less quality than dropping
most dimensions. **512 I8** is a useful starting point for a compact
index; keep **768 F32** when the original model output must survive.
The single extra session found in the top five by 768 I8 (39 versus
38) is a ranking change around a cutoff. It gives little reason to
expect quantization to improve relevance in general.

On SciFact, a quantized graph at 512 I8 added 3,124,192 bytes.
With `ef=200` and reranking it found 2,996 of 3,000 exact I8 top-ten
neighbors and 29,723 of 30,000 top-100 neighbors. That measures
agreement with exact search at the **same precision**. It says
nothing about whether the sources answer the query.

At 512 I8, SciFact's median top-100 search time fell from 10.71 ms
to 1.26 ms with the graph. The 81-document memory fixture went the
other way: 93 µs scanning and 160 µs with the graph. On small
collections, start with an exact scan. These times exclude encoding.

## Storage at 100,000 vectors

The separate [compact workload](../ann-benchmark.md) uses 100,000
clustered synthetic vectors at 256 dimensions, a group tag, ten
10,000-document commits and 100 held-out probes. There is no text or
inference here. Each method warms up once. Times cover top-ten search
on a single core with an open reader. The last column counts shared
neighbors on the worst query, compared with exact I8.

| Method | p50 ms | p95 ms | Overlap vs F64 | Overlap vs I8 | Worst vs I8 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exact F64 | 178.486 | 179.976 | 1.000 | .990 | 9 |
| Exact I8 | 114.870 | 115.251 | .990 | 1.000 | 10 |
| I8 graph, ef 100 | .839 | 1.439 | .887 | .889 | 0 |
| I8 graph, ef 200 | 1.371 | 2.061 | .945 | .950 | 0 |
| I8 graph, ef 500 | 2.597 | 3.338 | .968 | .974 | 7 |
| I8 graph, ef 1000 | 4.435 | 5.233 | .971 | .978 | 7 |

The F64 index occupied 420,803,183 bytes; I8 took 64,001,283 bytes,
**84.8% less**. The I8 graph sidecar added 36,323,721 bytes for a
combined 100,325,004 bytes. Building that graph took 25.97 seconds.
At `ef=200` one probe missed all ten exact neighbors. Raising `ef`
to 500 removed complete misses in this run. At 10,000 documents the
same generator already gave perfect overlap with exact I8 at `ef=100`.
Check both the tail and the mean on the intended dataset. The
[48-dimensional benchmark](ann.md) uses a different workload. In the
[recorded summaries](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/recall.json), `overlap_counts[i]` counts probes
that recovered exactly `i` of the ten neighbors. `zero_overlap_samples`
lists their sample IDs for the special case `i = 0`.

## Cost and reproducibility

The replay code is at Tallyho `13a56f9a7ba0cc4d9b1063d6d5ba111d9af458f0`.
The session exporter is at fast-resume `0b1f330abb56c6e110d7b75ecf14eea69a3099fe`
on the unpublished `blood` branch. The two session collections require that
exporter. The benchmark used
Blood 0.0.19 (`f147a5ac`), `--release --opt 3`, Linux x86-64 and an Intel
Core Ultra 7 356H. The host was shared. The encoder ran separately on
the local NPU, in an offline sandbox. It used the
[EmbeddingGemma 2 text model](https://ai.google.dev/gemma/docs/embeddinggemma/model_card_2),
270M Intel PTL revision `9be6e8b90982095dc05c2bd162e4b954ee4dbac7`,
SHA-256 `048e219d702d23cf19cb9a75e7595e61e320bc61a3919e0cbf1a30dfb5cc64f4`,
LiteRT-LM 0.20.1 and Intel NPU driver 1.38.0. The
[query prompt](https://huggingface.co/google/embeddinggemma-2/raw/main/config_sentence_transformers.json)
was `task: search result | query: ` followed by the query. Documents
used `title: none | text: ` followed by title, newline and body. The
encoder normalized outputs, handled overflow with `CHUNK_AND_AVERAGE`
and encoded documents in batches of up to eight.

Across the five main fixtures, one engine initialization plus warmup
took 226–256 ms. Warm query encoding medians were **11.6–12.5 ms**.
Encoding all SciFact documents took 222.2 seconds. Reducing the stored
dimension count happens after inference. A short-lived picker would
pay for startup, model access and cache refresh in addition to search.
These costs favor a reusable encoder outside the search engine.

The independent check recomputed 13,222,644 query–document similarities
from the input bytes, including the two title controls. All 5,239
exhaustive neural top-100 lists agreed, including short filtered lists.
All 677,172 reported vector scores across exhaustive and graph runs
agreed within `5e-15`. Run the [report verifier](../../tests/recall/report.py)
with `--check-cosine` to repeat the independent calculation. The
[recorded summaries](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/recall.json) also include paired gains and losses
against the lexical baseline. `source_sha256` identifies the original
fixture bytes before encoding.
