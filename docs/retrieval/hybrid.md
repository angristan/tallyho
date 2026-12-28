# Search dense embeddings and combine them with text

Supply one dense vector per document field and one for the query. Use the same
model revision and preprocessing for the whole embedding space, including any
distinct document and query prompts the model requires. Tallyho stores the
coordinates, ranks by cosine similarity, and can fuse that ranking with a text
query. These APIs need no model files or network access.
To learn a projection from local examples, see [Train a local text encoder](lsa.md).
For approximate retrieval on the same typed index, see
[HNSW with optional exact reranking](ann.md) and the
[recall and memory comparison](../benchmarks/methods/ann.md).
See [two studies of when to show answers](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014.md),
[earlier answer selection and confidence](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-012.md),
[earlier ranking comparisons](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-010.md) and
[pretrained retrieval and storage costs](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/recall.md).
For [conversation search](conversations.md), Tallyho can index one
vector per exchange, group the results by source and return citations.

## Try the CLI

The small vectors here are synthetic coordinates to illustrate the ranking.
Run these commands against a new index:

```sh
./th commit-vectors demo <<'JSON'
{
  "schema": {"retain_source": true, "fields": [
    {"name":"body","kind":"Text"},
    {"name":"dense","kind":"Bytes","indexed":false,"stored":true,"fast":true}
  ]},
  "documents": [
    {"id":"a","fields":[{"name":"body","value":{"Text":{"value":"kitten"}}}],
     "embeddings":[{"field":"dense","model":"example/v1","values":[0.8,0.6]}]},
    {"id":"b","fields":[{"name":"body","value":{"Text":{"value":"young cat"}}}],
     "embeddings":[{"field":"dense","model":"example/v1","values":[1,0]}]}
  ]
}
JSON

./th knn demo <<'JSON'
{"embedding":{"field":"dense","model":"example/v1","values":[1,0]},"k":1}
JSON

./th hybrid demo <<'JSON'
{"lexical":{"clauses":[{"field":"body","text":"kitten"}]},
 "embedding":{"field":"dense","model":"example/v1","values":[1,0]},"k":2}
JSON
```

`knn` returns `b` with cosine 1 and `total: 2`. Hybrid puts `a` first: its
lexical rank is 1 and its vector rank is 2. At the default weights its score
is `1/61 + 1/62`. Document `b` receives only `1/61`.

`commit-vectors` accepts the same `schema`, `analyzer`, `documents` and
`deletes` as `commit-typed`, with an optional `embeddings` array on each
document. For any field named in `embeddings`, the CLI checks every value
in that batch, including raw `Bytes` frames in `fields`. Invalid frames and
inconsistent dimensions for a field and model fail the batch. Other `Bytes`
fields remain opaque. Repeat the schema on every commit. Each upsert replaces the whole
document. Omitting its embedding removes the previous vector. Set `required`
on the field if every document must have a value.

## Embed text in a caller

Reserve a single-valued, stored `Bytes` field in a typed schema. Have your
encoder return `Vec<f64>` for the input text. Pass its output alongside the
text, then commit with `commit_typed` or stage with `upsert_typed`. For example,
in a Blood caller with a `tallyho` dependency:

```blood
priv fn article(schema: tallyho.Schema, id: str, text: str, values: Vec<f64>)
    -> tallyho.TypedDocument fails { tallyho.Error } {
    let doc = tallyho.TypedDocument { id: id.clone(), fields: [
        tallyho.TypedField { name: "body", value: .Text(text.clone()) }
    ] }
    tallyho.add_embedding(schema, mut doc, tallyho.Embedding {
        field: "dense", model: "example/v1", values: values.clone()
    })?
    move doc
}

priv fn find(index: tallyho.Index, text: str, values: Vec<f64>)
    -> tallyho.HybridPage fails { tallyho.Error } {
    let options = tallyho.ParseOptions { default_fields: ["body"] }
    let query = tallyho.parse_index(index, text, options)?
    tallyho.hybrid_search(index, tallyho.HybridQuery {
        lexical: move query,
        embedding: tallyho.Embedding {
            field: "dense", model: "example/v1", values: values.clone()
        }
    })?
}
```

Call `article` with the result of encoding the document and `find` with the
result of encoding the query. Replace `example/v1` in both with a stable model
identifier. To use vectors alone, call `knn(index, KnnQuery { embedding, k: 10 })`.
`embedding_field(embedding)` constructs a `TypedField` directly;
`decode_embedding(field)` returns the stored coordinates as `Vec<f64>` in
an `Embedding`, including any rounding applied on write.
`add_embedding` also checks the schema declaration and rejects duplicates.

## Coordinate precision

The existing helpers and `commit-vectors` default to `F64`. For a smaller
index, use a top-level `"storage":"F32"` or `"storage":"I8"` on
`commit-vectors`. This applies to every item in `embeddings` for that
commit. Raw `Bytes` in `fields` pass through unchanged. In Blood, select
precision separately for each vector:

```blood
tallyho.add_embedding_as(schema, mut doc, embedding, .I8)?
```

`embedding_field_as(embedding, .F32)` constructs the corresponding field
without a schema check. All three formats can coexist in one field and
index. Keep the same model ID when the encoder, preprocessing and output
dimensions are the same. Change it when, for example, truncating a
768-dimensional embedding to 512 dimensions.

| Storage | THV version | Coordinate bytes for d dimensions | Value on read |
| --- | ---: | ---: | --- |
| `F64` | 1 | `8d` | The original binary64 bits, including signed zero |
| `F32` | 2 | `4d` | Rounded to binary32, then widened to binary64 |
| `I8` | 3 | `8 + d` | Signed bytes with a binary64 scale per vector |

`F32` is lossless for inputs already in binary32. It rejects a vector if
conversion would produce an infinity or round every coordinate to zero.
An individual small value can round to signed zero. `I8` stores the
maximum absolute coordinate `s` and encodes each value as
`round((value / s) * 127)` with halfway cases rounded away from zero.
The reader reconstructs `(code / 127) * s`. Values use two's complement;
`-128` is reserved. The scale must be finite and positive, and at least
one code must have magnitude 127. For subnormal scales, the reader also
checks that the reconstructed values encode back to the same bytes.

Rounding is permanent. Exact scans and ANN reranking use the decoded
coordinates. A quantized HNSW graph is a separate choice: for instance,
you can keep binary32 coordinates for reranking while searching a byte
graph. Compaction preserves the original frame. To recover discarded
precision, reindex from the source embeddings or re-encode the text.
[Upgrade all vector readers](../compatibility.md#optional-behavior) before
writing compact frames.

## Storage and validation

- `indexed: false, stored: true, fast: true` lets the scan read projected
  bytes without opening document records. This uses the existing hex tag
  representation and increases directory size. The complete binary frame must
  fit the projected `Bytes` limit of 32,768 bytes.
- For larger vectors or a smaller directory use `indexed: false, stored: true`
  with `fast: false`. Each eligible record must then be read and decoded.
  `retain_source: true` preserves the full typed input including field order.
  Both approaches preserve `TypedDocument.stored` for the application.
- The frame starts with `THV` and a version byte, then length-prefixed UTF-8
  field and model names, a dimension count and the coordinates described
  above. Version 3 puts the scale immediately before the codes. Floats
  use little-endian byte order. Lengths and counts use unsigned `bind`
  varints. The table excludes this header and the cost of representing
  projected bytes as hex. The manifest and segment formats stay the same.
  Source, embeddings and deletes share a generation.
  An open reader stays pinned across commits and compaction until reloaded.
- Names are limited to 1,024 bytes each. A model ID must contain a non-space
  character. Supply 1–16,384 finite coordinates and a nonzero norm. The
  cosine calculation scales both inputs before squaring and clamps rounding
  error to `[-1,1]`.
- The schema describes `Bytes`; it carries no model or dimension registry.
  Missing vectors and other model IDs are skipped. A dimension mismatch
  for the selected field and model on any eligible row fails the query with
  `Invalid`. Use a new model ID for a change of dimension. Generic typed
  writes can supply arbitrary bytes; reserve the field for embeddings.
  A malformed frame or a copied frame with the wrong field name fails with
  `Corrupt`; an unknown frame version fails with `Unsupported`.

## Ranking and filters

`KnnQuery` takes `embedding`, `k` (default 10), and optional `tags`, `tag_filters`,
`ranges` and `allowed_ids` using [Query semantics](../search/syntax.md#global-filters).
For example, `"tags":[{"name":"lang",
"value":"en"}],"ranges":[{"name":"year","low":2020,"high":2025}]` requires
both an indexed language tag and a year in the inclusive range. An empty
`allowed_ids` admits no rows. Filtering and live-row checks precede decoding.
The exact scan visits all eligible rows and retains at most `k` winners.
`Page.total` counts all eligible embeddings meeting the minimum cosine,
including those outside the top `k`.

Use `min_cosine` to discard weak vector matches. The lower bound is
inclusive and must be finite in `[-1, 1]`. Omitting it accepts the entire
range. For example, on the demo above, this returns only `b`:

```sh
./th knn demo <<'JSON'
{"embedding":{"field":"dense","model":"example/v1","values":[1,0]},"min_cosine":0.9}
JSON
```

The option applies to `knn`, `hybrid` and `search-text`, and inside
`query` for `ann-knn` and `ann-hybrid`. In a hybrid search it removes
only vector evidence. The demo's `a` can still match `kitten` and
receive a lexical contribution. A cosine score measures similarity;
calibrate any decision to return an answer on representative queries
including cases with no answer.

`HybridQuery` takes `embedding` and a `lexical` query. Put shared `tags`,
`tag_filters`, `ranges` and `allowed_ids` **inside `lexical`**. Both branches apply them
before selecting winners. Clauses and nodes restrict only the lexical branch;
do not rely on a lexical clause to enforce access restrictions. An empty
lexical query has normal match-all semantics. Hybrid replaces `lexical.limit`
with `window` and rejects nonzero offset, explicit sort and tie-break fields.

| Option | Default | Meaning |
| --- | ---: | --- |
| `k` | 10 | Number returned, 1 through `window` (up to 10,000 for `knn`) |
| `window` | 100 | Candidates per branch, maximum 10,000 |
| `fusion` | `"Rrf"` | Reciprocal ranks or `"Relative"` scores |
| `rank_constant` | 60 | Integer from 1 through 1,000,000 |
| `lexical_weight`, `vector_weight` | 1 each | Finite nonnegative weights; at least one must be positive |
| `min_cosine` | absent | Minimum vector score before fusion; a lexical match remains eligible |
| `evidence` | absent | Optional [identifier or decision preference](#prefer-a-code-or-decision) |
| `answer` | absent | Optional [first-answer assessment](#decide-whether-to-show-an-answer); requires `evidence` |

`Rrf` gives each ID in the branch window `weight / (rank_constant + rank)`,
starting at rank 1. Even a negative cosine receives a positive vote.
The engine rejects a rank vote that underflows to zero.

`Relative` uses `weight × (score − low) / (high − low)`, with the minimum
and maximum taken separately over each branch's eligible window. For
example, cosines 0.9, 0.8 and 0.5 at weight 4 contribute 4, 3 and 0.
When every score is equal, even in a one-hit window, each receives the
full weight. A zero vote retains the candidate and its branch evidence.
`rank_constant` still needs to be valid. Increasing `window` or changing
filters can change contributions even for IDs whose rank stays the same.

Zero weight disables a branch; both inputs still require valid declarations.
The engine adds the votes and rejects nonfinite sums. Ties use ascending
stable ID. Each branch has a 16 MiB budget for retained IDs.

`HybridPage.candidates` counts unique IDs across the two windows before
trimming. Each hit includes its fused score and `lexical` and `vector`
evidence (`rank`, raw `score`, `contribution`), or `null` for an absent
branch. Candidates below both cutoffs cannot win. Increase `window` to admit
more candidates; fusion holds at most twice that many IDs.

## Prefer a code or decision

For short notes, add the user's original question and the name of a
stored text field to a `hybrid` request. `ann-hybrid` accepts the same
fields inside `query`. For example, with the demo index above:

```sh
./th hybrid demo <<'JSON'
{"lexical":{"clauses":[{"field":"body","text":"kitten"}]},
 "embedding":{"field":"dense","model":"example/v1","values":[1,0]},
 "k":2,"fusion":"Relative","vector_weight":4,
 "evidence":{"field":"body","text":"Which kitten did we choose?","intent":"Auto"}}
JSON
```

In this example neither document states a decision. `b` stays first.
The preference reads only eligible hits. It can move **one** ID to the
front before trimming to `k`. Use the returned order: a promoted hit
has `promoted` set to the reason and keeps its original score and votes.
An application that sorts the page again by score loses this preference.

- `Literal` looks for one distinct ASCII identifier, 3–64 bytes, starting
  with a letter and containing a digit. The separators `-`, `_`, `.`, `/`
  and `:` can join alphanumeric runs. A `+` can join runs or end the
  code. `AB-23` matches `AB-23.` but misses `ab-23`, `AB-230`,
  `AB-23/R` and `AB-23+`. The first eight eligible IDs
  in **each** branch can supply a literal match. Multiple distinct codes
  in the question disable this part of the rule.
- `Current` prefers confirmed or corrected wording; `Earlier` prefers
  proposals and superseded wording. Both keep the literal check. Only
  the top two fused IDs compete on wording, with a cosine difference
  of at most 0.15 if both have vector scores, otherwise a shared lexical
  score at least half the stronger one. Conflicting cues are neutral.
- `Auto` (default when `evidence` is present) infers one of these intents
  using [English and French words](../../tallyho/retrieval/evidence.blood). Ambiguous
  questions use `Literal`. With an inferred time preference, a close
  second hit can win if it alone supplies the requested kind of value
  and its status is at least as favorable and free of conflict. A bare
  confirmation cannot displace a value on wording alone. Parts of
  identifiers never supply values or status. These rules can misread
  negation or a quoted decision.
- `Expanded` infers additional English and French cues and applies
  stricter [value checks](#decide-whether-to-show-an-answer) when
  comparing replies. It can also inspect more citations in a
  [passage search](conversations.md#read-the-evidence). Try it on
  examples with known answers before changing an application's policy.
- `AnswerType` keeps `Auto` intent inference and document order.
  It refines the [answer decision](#decide-whether-to-show-an-answer)
  and can select a different [assistant reply](conversations.md#read-the-evidence)
  within a source. The [0.15 study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-015.md)
  measures these two effects separately.
- `Support` uses `Expanded` intent cues and looks for the subject and
  requested value together in [notes](#check-for-local-support). In
  [conversations](conversations.md#read-the-evidence) it can use the
  user's question to interpret a short assistant reply.

`text` must be nonblank and at most 8,192 UTF-8 bytes. `field` defaults
to `body` and must name a stored `Text` field (name up to 1,024 bytes).
The selected values in each inspected document may total at most 65,536
bytes. Exceeding a byte limit returns `Limit`. Omitting `evidence` skips
these reads. [`search-text`](lsa.md#index-and-query) uses the fitted
model's input field and query text, so its `evidence` takes the intent
string directly. [Passage search](conversations.md#read-the-evidence)
can also choose another exchange in the same conversation.

## Search short notes without a vector

For ordinary browsing, use a `Query` and `search`. To get a suggested
answer as well, call `search_notes` on a typed index with a stored text
field. It takes the lexical query (including permissions and filters),
the original question as `EvidenceQuery`, `k` and `window`. It applies
the same preferences as hybrid search, then checks lexical support
before trimming. The returned `HybridPage` contains only lexical votes.
The single branch uses RRF with constant 1. Read `hit.lexical` for the
original BM25 rank and score. In the example, `allowed` is a `Vec<str>`
of document IDs the caller may read.

```blood
let words = tallyho.analyze(text, tallyho.Analyzer {})?
let clauses = tallyho.question_clauses("body", words.view_of())?
let query = tallyho.Query { clauses: move clauses, allowed_ids: .Some(allowed) }
let page = tallyho.search_notes(index, query, tallyho.EvidenceQuery { text }, 5, 100)?
```

Use the field's analyzer. [`question_clauses`](../../tallyho/retrieval/question.blood)
is optional. It keeps each original token once, gives function words
and common question cues less weight, then adds simple English stems
or plural variants. It accepts 1–256 analyzed tokens of up to 1,024
bytes each, including duplicates. Expansion stops at 256 clauses. Use
your normal query builder for phrase syntax or a different language.
An empty token list is invalid. The clause builder does not set the
evidence policy. In the [confirmation study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014.md),
the `questions` option also selected `intent: .Expanded`. The example
above uses `.Auto`.

The CLI accepts the same inputs. For example, on a fresh index:

```sh
./th commit-typed notes <<'JSON'
{"schema":{"fields":[{"name":"body","kind":"Text"}]},
 "documents":[{"id":"a","fields":[{"name":"body","value":{"Text":{"value":"R8-4: six cases."}}}]}]}
JSON
question='How many cases for R8-4?'
terms=$(jq -nc --arg text "$question" '{text:$text}' | ./th question-clauses)
jq -nc --argjson terms "$terms" --arg text "$question" \
  '{lexical:{clauses:$terms,allowed_ids:["a"]},evidence:{text:$text},k:1}' |
  ./th search-notes notes
```

This returns `Show`. Replacing “six cases” with “6 kg” leaves the hit
visible with `MissingValue`. Both CLI questions and evidence text are
limited to 8,192 bytes. `search-notes` defaults to `k: 10, window: 100`.

### Check for local support

To try both options, replace the clause builder and evidence in the
Blood example above:

```blood
let clauses = tallyho.support_clauses("body", words.view_of())?
let query = tallyho.Query { clauses: move clauses, allowed_ids: .Some(allowed) }
let evidence = tallyho.EvidenceQuery { text, intent: .Support }
let page = tallyho.search_notes(index, query, evidence, 5, 100)?
```

[`support_clauses`](../../tallyho/retrieval/support_clauses.blood) starts with
`question_clauses`, downweights more conversational words and adds up
to eight optional ordered pairs (`raw_phrase`, slop 2, boost 0.25) and
16 English or French variants (boost 0.35). Use 1–256 nonempty tokens.
Each token and the field name must fit in 1,024 bytes. The
builder emits at most 256 clauses **total**. Use a field with positions.
For a field without positions, keep `question_clauses`. Either builder
works with either intent. Extra forms can also match unrelated words.

With [`Support`](../../tallyho/retrieval/support.blood), a requested code and value
must occur in the same sentence of one stored text value. For example,
“R8-4 is packed. R8-5 holds six cases.” cannot establish a count for
R8-4. The check counts distinct subject stems in a sliding window of
16 words. For numbers, dates, times and colors, the window must also
contain a compatible value beyond the question's words. Names and
identifiers are checked across the sentence. Units, numbers and words
such as “color” alone cannot establish the subject. Sentence breaks
include a period followed by Unicode whitespace, `!`, `?`, a newline
and Unicode line and paragraph separators. A period inside `GX.21`
keeps the identifier together.

The checks use the same unit and date rules as `AnswerType`. They recognize
additional requests such as brands, sizes and serial numbers. A question
about a phone can ask for its location, a verification code or a phone
number. Only the last of these requires 7–15 digits. Spaces, including
nonbreaking spaces, and hyphens can separate digit groups. This checks
the shape of the text; it cannot tell whether the number works. A note
cannot use a bare number as the `AnswerType` shortcut for a count.
Under `Terms`, a compatible value can suffice with one shared subject
stem for a short question. The usual 1.4× lead over a rival still
applies unless an exact code or matching status qualifies for an
exception. Under `Cosine`, the `Expanded` exception applies; the
`AnswerType` half-gap does not.

These rules can reject facts split across sentences and accept a
nearby value for the wrong subject. On the [0.16 fictional notes](../benchmarks/retrieval-016.md#short-notes),
the combination ranked more targets in the first five but showed fewer
correct answers than `Auto`. Check precision and correct coverage on
examples that include unanswerable questions. Keep the ranked hits
available when the engine abstains.

## Decide whether to show an answer

For short notes, a good topic match can still lack the requested fact.
To distinguish a proposed answer from a page for browsing, add `answer`
to `hybrid`, `ann-hybrid` (inside `query`) or `search-text`. Supply
`evidence` as above. For example, on the demo index:

```sh
./th hybrid demo <<'JSON'
{"lexical":{"clauses":[{"field":"body","text":"kitten"}]},
 "embedding":{"field":"dense","model":"example/v1","values":[1,0]},
 "k":1,"window":100,
 "evidence":{"text":"How many kittens were confirmed?"},
 "answer":{"min_cosine":0.72,"min_gap":0.03}}
JSON
```

The example returns `a` with `answer: "MissingValue"`. The text
“kitten” matches the topic but gives no quantity.

In Blood, set `HybridQuery.answer` or `TextSearch.answer` to
`.Some(AnswerPolicy {})`. On a successful page, present the first hit
as an answer only for `.Some(.Show)`. Every other decision recommends
abstention. You can still display `hits` as search results. The check
leaves their order, scores and count intact. Without the option,
`HybridPage.answer` is `.None` and the JSON field is absent. Treat a
missing decision as unassessed, including with [older readers](../compatibility.md).

The [check](../../tallyho/retrieval/answer.blood) runs after any preference and
before trimming to `k`. Only the eligible branch windows participate.
An ANN miss, a small `window` or a vector cutoff can hide a competitor.

| Decision | Meaning |
| --- | --- |
| `NoMatch` | No eligible hit in either window |
| `NoVector` | The winner has no vote from the vector branch |
| `Weak` | Its cosine falls below the floor or it lacks lexical support |
| `MissingText`, `TooLong` | No nonblank evidence, or its assessment exceeds the read limit |
| `MissingCode` | The requested code is absent |
| `MissingValue` | A requested value is absent, or the exact code lacks topical support under the stricter checks |
| `ConflictingStatus` | The text indicates the opposite of the requested status |
| `Ambiguous` | Several distinct codes in the question, or insufficient support for this winner |
| `Show` | The winner passed the checks below |

`answer.basis` selects the test:

- `Auto` uses `Terms` for an enabled vector branch with a built-in model
  ID and `Cosine` otherwise. Built-in IDs start with `lsa-v1:` or
  `sketch-v1:` followed by exactly 64 lowercase hexadecimal digits. Use
  `Cosine` explicitly for an external model with that naming scheme.
  With `vector_weight: 0` or a missing `search_text` projection, an
  otherwise eligible lexical winner gets `NoVector` under `Auto`.
  Choose `Terms` to assess the lexical fallback.
- `Terms` requires a positive lexical score and supporting words in the
  stored text. Normally at least two distinct stems and half the topical
  query stems must match. The lexical winner must lead another eligible
  hit by a factor of at least 1.4. A matching code or clear status allows
  one shared topical stem and can waive the lead. A code plus a requested
  value can also qualify. Status and question intent words alone cannot
  supply that stem. For “What is currently confirmed about the bridge?”,
  the reply “Currently confirmed” lacks a topic and gets `Weak`.
  A promoted result still needs at least half the best competing lexical
  score. `search_notes` always uses this basis. The choice of basis
  affects the assessment after ranking and never changes hit order.
- `Cosine` uses the floor and gap below. This is the default for a
  pretrained encoder with its own model ID.

`answer: {}` uses the example's defaults. `answer.min_cosine` is a
finite number in [−1, 1] and never filters retrieval. `answer.min_gap`
is finite in [0, 2]. Normally the winner must rank first by cosine
and lead the next eligible vector by at least that gap. This requires
two vector hits even with a zero gap. An exact code or unambiguous
matching status can waive the gap for a cosine winner, including a
singleton. The same support can qualify a promoted hit within 0.08
of the best competing cosine. The cosine floor still applies.

With `evidence.intent: "Expanded"` or `"Support"`, a supplied value and a strong
lexical lead can also qualify a close cosine winner. It must pass
the `Terms` test above and have a competitor in each window. This
exception cannot qualify a lower-ranked vector.

With `evidence.intent: "AnswerType"`, an ordinary cosine winner
at or above `min_cosine + min_gap` needs half the usual lead.
With the defaults this means a lead of **0.015 at 0.75 or higher**,
and 0.03 from 0.72 up to 0.75. The floor, direct evidence exceptions
and requirement for a rival to measure a lead still apply. The
[value checks](../../tallyho/retrieval/note_value.blood) distinguish dates from
quantities and check units, prices and rates. A recognized code in
a confirmation question or one with at least three topical stems
also needs a matching topical stem. `Terms` uses the text checks
without applying the cosine thresholds.

The check recognizes a limited set of English and French requests for
counts, measurements, dates, times, colors and names. It looks for a
value beyond the question's own words. With `Terms` or `Expanded`,
it also checks units for recognized measurements, checks the noun
for some counts and distinguishes calendar dates from times of day.
For example, `GX-21 at 07:30` supplies a time but gives no seat
count. Both `5 hrs` and `5hrs` can supply a duration; `5h30` is a
clock reading. If the question mentions `7:30`, `07:30` and `7 h 30`
repeat the same time. A capitalized place can look
like a person, and an unrelated quantity can pass. With `Terms` or
`Expanded`, an exact code alone can also yield `MissingValue` on
a confirmation question or one with at least three topical stems if
the reply supplies neither a value nor a shared topical stem.
Tune thresholds on held-out examples for your encoder and workload.
See the [0.14 answer
checks](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-014.md#notes-rank-and-answer-separately)
and [earlier false returns](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/retrieval-012.md#when-to-show-a-note-as-an-answer).
`Show` is a heuristic: verify the cited text before relying on it. If
ranking itself needs an oversized field, the existing `Limit` error
still applies.
