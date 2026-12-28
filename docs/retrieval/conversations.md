# Search long conversations

Use `search_passages` when a conversation covers many topics and you want
to open the exchange that matched. A result includes the source ID, the
messages that supplied the text and optional context on either side.
A long thread gets one place in the results. Use
[`best_passage`](../results/passages.md) for a lexical excerpt from a document you
already found.

Start with [a text-only question](#ask-a-question-without-vectors) or
[the vector example](#try-it-with-the-cli). See [coverage with one and two citations](../benchmarks/retrieval-016.md#conversation-citations),
[measured costs](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/passages.md) and the
[replay instructions](../benchmarks/methods/passages.md).

## Try it with the CLI

This example uses two hand-written vectors so it runs without a model.
A proposal and a decision live in the same conversation. The first call
shows exactly what the application needs to encode.

```sh
(
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
idx="$tmp/index"

cat > "$tmp/batch" <<'JSON'
{"scope":"relay","model":"example/v1","dimensions":2,"storage":"I8",
 "sources":[{"id":"race","messages":[
   {"id":"q1","role":"user","text":"Start at midnight?"},
   {"id":"a1","role":"assistant","text":"Pending a permit."},
   {"id":"q2","role":"user","text":"What time did the ranger approve?"},
   {"id":"a2","role":"assistant","text":"The permit says 04:40."}
 ]}]}
JSON

th plan-passages "$idx" < "$tmp/batch"
printf '{"batch":%s,"expected_generation":0,"vectors":%s}\n' \
  "$(cat "$tmp/batch")" \
  '[{"source":"race","ordinal":0,"text":"Start at midnight?\nPending a permit.","values":[0.8,0.6]},
    {"source":"race","ordinal":1,"text":"What time did the ranger approve?\nThe permit says 04:40.","values":[1,0]}]' |
  th commit-passages "$idx"

cat > "$tmp/query" <<'JSON'
{"scope":"relay","embedding":{"field":"dense","model":"example/v1","values":[1,0]},
 "second_match":true,"context":0}
JSON
th search-passages "$idx" < "$tmp/query"
th plan-passages "$idx" < "$tmp/batch"

echo '{"field":"dense","model":"example/v1","dimensions":2,"quantized":true}' |
  th build-ann "$idx" "$tmp/relay.ann"
printf '{"query":%s,"search":{"ef":10}}\n' "$(cat "$tmp/query")" |
  th ann-passages "$idx" "$tmp/relay.ann"
)
```

The winning passage has ordinal `1` and cites `q2` and `a2`. The second
match cites `q1` and `a1`. The repeated plan has no encoder inputs.
For lexical search, omit `embedding` and supply, for example,
`"lexical":{"clauses":[{"field":"body","text":"ranger"}]}`.
Supply both to fuse their rankings. To index only text, omit `model`,
`dimensions` and `vectors`.

## Ask a question without vectors

For a text-only index, `question-clauses` turns a plain English or
French question into weighted terms. Pass the original question as
`evidence` to let the engine compare the replies. These are separate
choices. This example uses both, as in the
[lexical question comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014.md#conversations-the-right-source-can-cite-the-wrong-exchange).
It runs with `th` and `jq` on a fresh index.

```sh
(
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
idx="$tmp/index"
th commit-passages "$idx" <<'JSON'
{"expected_generation":0,"batch":{"scope":"relay",
 "sources":[{"id":"race","messages":[
   {"id":"q1","role":"user","text":"What time was proposed for the relay?"},
   {"id":"a1","role":"assistant","text":"We proposed midnight."},
   {"id":"q2","role":"user","text":"Did the ranger reply?"},
   {"id":"a2","role":"assistant","text":"The approved time is 04:40."}
 ]}]}}
JSON

question='What time was approved for the relay?'
terms=$(jq -nc --arg text "$question" '{text:$text}' | th question-clauses)
jq -nc --arg question "$question" --argjson terms "$terms" \
  '{scope:"relay",lexical:{clauses:$terms},k:5,window:12,
    evidence:{text:$question,intent:"Expanded"},second_match:true,context:1}' |
  th search-passages "$idx"
)
```

Read `hits[0].passage.parts` to locate the messages. Without `evidence`
the proposed time ranks first. With it, `promoted` is `Current` and
the first match contains `a2` (04:40). The proposal in `a1` appears in
both `second_match` and `before`. Display it just once. In a long
conversation two relevant exchanges can be far apart, so a second
match can be more useful than extra surrounding text.

## Split at message boundaries

`split_passages(messages, options)?` takes a conversation in its original
order. `th split-passages` reads `{"messages":[...],"options":{...}}`
without opening an index. Each `PassageMessage` has a unique `id`, a
nonempty `text` and an optional `role` (default `""`). Tallyho neither
interprets timestamps nor reorders messages.

- Each exact `user` role starts a passage. Adjacent messages stay together
  when they fit. An initial system message can form its own passage.
- `PassageOptions.max_bytes` defaults to 1,536 (4–65,536). `max_messages`
  defaults to 8 (1–64). The separator between messages is one newline,
  which counts toward the byte limit. An oversized message starts a new
  passage. Its final piece can share space with the next reply.
- For an oversized message, the splitter looks in the latter half of the
  available bytes for a line or sentence end, then whitespace. Otherwise
  it breaks at a UTF-8 scalar boundary. This heuristic may split a word,
  a grapheme cluster or a code block. It preserves whitespace and adds
  no overlap.
- Each `PassageChunk` has a zero-based `ordinal`, `text` and `parts`.
  Each part gives `message_id`, `role` and `[start, end)` byte offsets
  **in that original message**. Join the slices with `"\n"` to reproduce
  the passage. The inserted separators have no source offset. One long
  message can supply parts to several chunks.

The indexed text and encoder input are the same string, without IDs or
role labels. The application adds any model-specific prompt. Size your
passages for the encoder's token budget; Tallyho's limit counts bytes.

## Replace sources in Blood

Reserve a dedicated index directory. `PassageBatch` has one `scope`,
a list of `sources` (`id` plus `messages`) and a list of source IDs
in `deletes`. Supply each changed conversation in full. Other
sources and scopes stay untouched. An empty list of messages is invalid.
To remove a conversation, use `deletes`, even if it has many passages.

```blood
priv fn refresh(root: str, batch: tallyho.PassageBatch,
                encode: str -> Vec<f64> fails E)
    -> Option<tallyho.PassageReceipt> needs { std.sys.Fs } fails { tallyho.Error, E } {
    let .Some(update) = tallyho.plan_passages(root, batch)? else { return .None }
    let vectors: Vec<Vec<f64>> = []
    for input in tallyho.passage_plan(update).inputs {
        vectors.push(encode(input.text)?)
    }
    tallyho.publish_passages(move update, vectors)?
}
```

1. `plan_passages` compares the batch with one snapshot. It stages
   replacements and tail deletions without publishing. It checks the
   configured analyzer and projected writer size before inference.
   `passage_plan` returns a view of `generation` and the missing `inputs`,
   ordered by source position and then by ordinal. The plan holds no file
   lock or mapped reader while the encoder runs.
2. Embed each input with the declared model and preprocessing. Supply one
   nonzero finite vector of the declared width per input, in order.
   The library validates shape and values. The caller owns the association
   between text and vector. Discarding an update cancels the planned work.
3. `publish_passages` consumes the plan. It commits rows, citations,
   vectors, deletions and model declarations atomically. `None` at either
   stage signals a stale base. Reconcile the latest source data and plan
   again. For `Uncertain`, reopen and inspect the published generation
   before retrying. A clean update also checks for competing publications.
4. For repeated checks, `plan_passages_with_reader(mut reader, batch)?`
   reuses the mappings of an [AutoReader](../indexing/live-readers.md). It checks
   `CURRENT` even within the usual refresh interval. Publication leaves
   that reader on its prior generation. Use a zero interval and call
   `request_index` to see the next commit. Reading a changed generation
   still costs a reload.

The CLI plans again at `commit-passages`. Send the same `batch`, copy
`generation` from the plan into `expected_generation` and supply the
ordered `vectors`. The CLI checks every `source`, `ordinal` and `text`.
Omitting `expected_generation` bases the commit on the latest state at command
start. Include it for any read-modify-write workflow.

### What gets reused?

Tallyho reuses stored vectors within one source when text, model,
dimension and [storage precision](hybrid.md#coordinate-precision)
match. An inserted exchange can shift every ordinal without requiring
inference for the old text. A changed role or message ID can require a
new citation record even if the encoder input stayed the same. Repeated
new texts still have separate plan entries. A lexical-only replacement
removes vectors on the replaced source.

`PassageReceipt` reports the resulting `generation`, newly `encoded`
vectors, `reused` vectors (including unchanged ones), `unchanged` rows,
row `upserts` and row `deletes`. `encoded + reused` counts the vector
rows supplied by the replacement sources. Counts can overlap: a moved
passage is both reused and upserted. A clean refresh of an existing
index keeps the generation. The first publication initializes the index,
even for a delete that finds nothing.

The passage schema uses keyword `scope` and `source`, integer `ordinal`,
text `body` and optional projected bytes `dense`. The manifest checkpoint
reserves each model name's dimension across scopes and partial updates,
including after deletion. Use a new name when changing the model,
prompt, truncation width or preprocessing. Storage can be `F64` (default),
`F32` or scaled `I8`. The index analyzer must remain compatible. Use
ordinary compaction and [garbage collection](../indexing/maintenance.md#collect-unreferenced-segments);
keep generic writers and application checkpoints out of this directory.

## Read the evidence

`search_passages(index, request)?` and
`ann_passages(reader, request, search)?` return a `PassagePage` from
one snapshot. `request` is a `PassageQuery`. `scope` is required. Provide
a lexical query with clauses or nodes, an embedding on `dense`, or both.
Exact search skips rows without a vector for the requested model. An
unknown model gives no vector hits. A width mismatch for a declared
model returns `Invalid`. For graph search, the embedding must match
the graph's field, model and width.

| Field | Default | Meaning |
| --- | ---: | --- |
| `k` | 10 | Number of distinct sources to return |
| `window` | 100 | Maximum distinct sources per branch, `1 <= k <= window <= 10000` |
| `context` | 1 | Up to eight passages **per side**, in chronological order |
| `second_match` | false | Include a second eligible match from the winning branch when available |
| `min_cosine` | absent | Inclusive floor for vector scores only |
| `fusion` | `"Rrf"` | Combine source ranks or use `"Relative"` scores |
| `evidence` | absent | Original question and optional intent for citation selection |
| `rank_constant` | 60 | Reciprocal rank offset, 1–1,000,000 |
| `lexical_weight`, `vector_weight` | 1 each | Finite nonnegative weights. Zero disables a branch. |

Put shared `tags`, `tag_filters`, `ranges` and `allowed_ids` in `lexical`,
even on a vector-only search. These [filters](../search/syntax.md#global-filters) apply
to exact and ANN searches. A `source` tag restricts the conversation;
an `ordinal` range restricts positions. ID masks use passage IDs. Scope
and these filters apply to both rankings, both matches and neighboring
context. A missing or denied neighbor stops that direction. Lexical
clauses and `min_cosine` select evidence; neighboring context can contain
text that failed to match. Set `context: 0` to omit it. The second match
can also appear as a neighbor. Use its ordinal to deduplicate display.

Each branch ranks a source by its maximum eligible score. Ties within
a source favor earlier ordinals. Source ties use ascending source IDs.
A single active branch returns raw scores. When both are active, the
[fusion rule](hybrid.md#ranking-and-filters) uses the one-based **source**
rank for `Rrf` or normalizes the source maxima for `Relative`.
Each hit retains both available evidence records
(`ordinal`, `rank`, `score`, `contribution`). The larger contribution
selects `passage`; a tie selects the vector branch. `second_match` has
its own raw `score`, `id` and `passage` and contributes no extra weight.
The page's `candidates` counts the union of the bounded source windows.
`lexical.limit` is ignored. Leave offset, sort and tie-break unset.

To prefer an exact identifier or a decision, add for example
`"evidence":{"text":"Which time did we decide on?","intent":"Current"}`.
The [same intents and code rules](hybrid.md#prefer-a-code-or-decision)
work with lexical, vector and combined search. Only user, assistant
and unlabelled text can identify an exchange. Only assistant or
unlabelled text supplies decision cues. `Support` requires an assistant
role for those cues. Other roles still participate
in ordinary search.

An exact code can promote one source to the front. The engine checks
the first eight sources in each branch. Within an eligible source it
looks at the leading passage, its eligible runner-up and the other
branch's best passage. An exact code can win regardless of the score
gap. The other branch can supply it outside the leading pair.

For a time preference the engine compares close matches in the first
eight sources of the combined ranking. To win on status, the runner-up
must be within 0.15 cosine or have at least half the original lexical
score. With `Auto` or `Expanded`, only the reply or unlabelled text
can supply a requested value or status. A bare confirmation cannot
displace a supplied value on wording alone. Both intents keep the
leading citation when these signals tie.

`AnswerType` keeps `Auto` source order. The question must contain
no code and ask for exactly one recognized kind of answer: a quantity
or an identifier. “How many items per code?” triggers both cues, so
the preference stays off. When enabled, the winning branch's
runner-up can break a tie in status and value support. It must
contain a complete qualifying value in an **assistant** reply where
the first match lacks one. It must also be within 0.08 cosine or
score at least 80% of the leading lexical match. This check covers
up to the first eight returned sources. A change sets
`promoted: "AnswerType"`. See the [paired results](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-015.md)
for how often it helped.

In the relay example, changing only `intent` to `"Support"` keeps the
proposal first. Neither message in the second exchange mentions the
relay. To see the preference in action, start over with this text for
`q2`: “After the ranger checked the weather, did we get a relay update?”
Use [`th support-clauses`](hybrid.md#check-for-local-support) in place of
`th question-clauses` and set `intent` to `"Support"`. The first citation
now includes `a2` and reports `promoted: "Support"`. In Blood, set
`intent: .Support` in `EvidenceQuery`.

For a question with subject words and no literal code, `Support`
compares up to four eligible passages in the winning branch of each
of the first eight returned sources. A challenger needs a shared
subject stem in a `user` or `assistant` message and a nonempty
`assistant` reply. Only assistant text supplies values and status.
For example, “How many bags?” can supply the noun for “Six.” A bare
number cannot supply a measurement. Unlabelled text can still match
a literal code. Questions containing codes use the existing code
and status rules with the assistant restriction on values and status.

A challenger must score at least half the leading lexical score or
fall within 0.08 cosine. A new value can win with equal or better
status. Better status cannot displace a supplied value. On a tie,
more shared subject words in the reply can win if total overlap
doesn't fall and the lexical score reaches 80% (or cosine is within
0.08). Otherwise the earlier choice stands. A switch sets
`promoted: "Support"` and records `preference_rank` for ranks 3 and 4.
Check the citation: a matching question can accompany an unrelated
reply. This comparison leaves source scores and order intact.

If `Expanded` infers a time preference without a single distinct code,
it can also inspect eligible passages at ranks three and four of the
winning branch. Each must be within 0.08 cosine or have at least half
the original lexical score. Selecting one sets `preference_rank` to
3 or 4. The extra passages have no effect on branch scores or the
source rank. The check stops once a favorable, unambiguous reply
supplies the requested kind of value. `Auto`, explicit time preferences
and questions with a single code compare status only within the leading
pair.

With explicit `Earlier` or `Current`, chronology can break a tie in status within
0.08 cosine or at least 80% of the best lexical score. Earlier ordinals
win for `Earlier`, later ones for `Current`. Passage queries support
citation selection only; [answer assessment](hybrid.md#decide-whether-to-show-an-answer)
applies to document queries. A selection change sets `promoted`. The source keeps
its score and branch maxima. If the primary citation changes, requesting
`second_match` also returns the original winner. Context follows the new
primary. The engine considers the alternative even if `second_match` is
false. See [the 0.14 confirmation](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014.md#conversations-the-right-source-can-cite-the-wrong-exchange)
and [the 0.12 comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-012.md#which-exchange-answers-the-question)
for how often a second match or adjacent context supplied the answer.

New passage indexes use catalog version 2. A message part with
`continues: true` ends inside a longer message. The preference ignores
ambiguous words at split boundaries without opening a denied neighbor.
Tallyho 0.10 also reads and updates version 1 in place, preserving its
original encoding. Since that catalog lacks the end marker, the preference
conservatively ignores the trailing run of a single-part passage. Rebuild
from the original messages to get version 2. Use a 0.10 reader for a new
catalog; the underlying segment format is unchanged.

For ANN, [build or sync](ann.md) a matching graph and use `rerank: true`.
`ef` budgets eligible passages. Set `1 <= k <= ef <= 10000`. By default,
the graph can explore a wider neighborhood to find eligible rows.
Adaptive reranking skips traversal and sets `exact_fallback: true`
when an explicit allow-list has at most `ef` distinct IDs and the graph
has more than `ef` live vectors. Set `adaptive: false` for fixed traversal
breadth without this shortcut.

Tallyho groups the candidates, then scores the eligible vectors of the
shortlisted conversations against the stored coordinates. It checks up
to `k` sources for vector-only results and `window` for hybrid results.
For a literal code, vector-only search also refines up to the first
eight sources within `window`, even when `k` is smaller.
This can recover a distant second match. A conversation missed by the
graph can still be absent. If the scan examined only part of the index
and failed to fill that shortlist, Tallyho scans all eligible vectors and
sets `exact_fallback: true`. Selective filters can make this expensive.
When the scan examines every live vector, no fallback is necessary.
The graph can return every vector and still leave a partial scan if the
reranking budget runs out. A false flag alone does not establish exactness.

Store the scope, source, original message IDs, byte ranges and the
application's source revision with a citation. A passage ID identifies
an ordinal in one scope and source; later edits can change the text at
that ID. Scope limits returned rows. BM25 statistics and graph traversal
can still span scopes. Keep independent security domains in separate
indexes. A high score can point to an abandoned proposal; check the
source before treating a retrieved claim as a decision.

## Limits

- Scope, source and message IDs must be nonblank and at most 1,024 UTF-8
  bytes each. A role can use 256 bytes. One source can have up to 65,536
  messages and 65,536 chunks. Message text, IDs and roles together have
  a 16 MiB input budget. Emitted copies of IDs and roles have a separate
  16 MiB budget.
- The batch must name at least one source or deletion, with no duplicate
  source IDs. The input and the [writer](../indexing/writer.md) each have a 64 MiB
  budget. The writer charges projected records, including hexadecimal
  vector bytes, escaped citations and tombstones. Up to 100,000 old rows,
  100,000 replacement rows and 100,000 pending changes are allowed per
  update. A projected vector frame must fit 32,768 bytes.
- Up to 1,024 distinct model declarations must fit the 512 KiB checkpoint
  and the [manifest limits](../contracts.md). The writer rechecks those limits
  after splitting a batch into segments. Normal analyzer, query, segment
  and graph limits still apply.
- `lexical` must fit 16 MiB when serialized, including at most 100,000
  entries in `allowed_ids`. The required scope uses one of the 1,024
  slots shared by `tags`, `tag_filters` and `ranges`. The serialized result
  page has its own 16 MiB limit; reduce `k`, `context` or `second_match` on `Limit`.
