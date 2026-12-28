# Passages and highlights

Call `tallyho.best_passage(index, request)` with a `tallyho.PassageRequest`
to select one excerpt from a stored text field. Use [highlighted search](#search-with-highlighted-fields)
for a whole page or [`snippet`](../analysis/analysis.md#rendering-a-preview) for the first match.
For search across conversations, [index individual exchanges](../retrieval/conversations.md)
and retrieve the highest-scoring passage from each conversation.

```json
{
  "id": "a",
  "field": "title",
  "query": {"clauses": [{"kind": "prefix", "text": "ca"}]},
  "width": 3,
  "open": "<b>",
  "close": "</b>"
}
```

For `cat ... car` with two other live titles containing only `cat`,
the rarer word `car` wins. The result is a `tallyho.Passage`:

```json
{
  "value_index": 0,
  "start": 8,
  "end": 11,
  "text": "car",
  "html": "<b>car</b>",
  "spans": [{"start": 0, "end": 3}],
  "score": 0.980829
}
```

`id`, `field` and `query` are required. `width` defaults to 160 UTF-8 bytes.
`value_index` counts only values of the requested field in input order,
starting at zero. `start` and `end` delimit the excerpt within that value.
Each span is relative to
`text`. All offsets count UTF-8 bytes, include the start and exclude the end.
By default the excerpt can cut through context words but preserves Unicode scalars.

**Use trusted delimiters only.** `open` and `close` default to `<mark>` and
`</mark>`. The renderer inserts both verbatim. Keep them under application
control. It escapes `&`, `<`, `>`, `"` and `'` throughout the source text,
including inside marks. Two empty delimiters return escaped text without tags.
Use `html` only in HTML element content. The original `text` remains unescaped.

## Selection

The [snippet matching rules](../analysis/analysis.md#rendering-a-preview) apply. The
caller chooses the document; the function does not check the entire query.
Only positive text matches in this field score. A phrase must match in the
value before any of its members can score. A window may contain only some
members. Skipped tokens stay unmarked. Even if slop allows a search to
match across values, that phrase contributes no highlights or score unless
it also matches within a single value.

Each complete matched token contributes once, even if several clauses match it.
For `N` live documents with the field and `df` containing the matched indexed
spelling in that field, its weight is `ln((N + 1) / (df + 0.5))`, rounded to
millionths with a minimum of one millionth. Repetitions add weight. Query
boosts and document ranking options have no effect. Overlapping and touching
spans merge for display.

Each value has its own windows. The highest sum across all values wins.
Ties favor the first value, then the earliest window within it. If no
complete match fits, the result starts at byte zero of the first value,
with score zero and no marks. The renderer
builds HTML only for the selected window.

## Choosing boundaries

Set `boundary` on the request to control the context around the winning
matches. All modes preserve the winning value, score and complete marked
tokens. The excerpt stays within `width` bytes before escaping and markup.
If there are no visible spans, all modes keep the original window.

- `"scalar"` (default) keeps the earliest winning window.
- `"word"` treats each run of non-whitespace Unicode scalars as a word,
  including attached punctuation. It uses Blood's `std.text.is_whitespace`
  on the original value, independently of the analyzer and stopword list.
  It takes the earliest whole word that leaves room for all matches through
  the end of the last matching word, then includes as many following whole
  words as fit. If no such window fits, it uses `"scalar"`.
- `"sentence"` takes the smallest run of complete sentences containing all
  winning marks, omitting surrounding whitespace. If that exceeds the byte
  limit or would trim a match, it tries `"word"`, then `"scalar"`.

For example, with `oversize fox ok tail`, a match on `fox` and `width: 6`,
the default gives `ze fox`. Both opt-in modes give `fox ok` at bytes `[9, 15)`.

Sentence breaks occur at CR, LF, U+2028, U+2029 and after
`. ! ? … 。 ！ ？ ؟ ।`, even without intervening spaces. Adjacent runs of
these marks and closing characters (`" ' ) ] } ” ’ » 」 』`) stay with the
preceding sentence. The value edges also count as boundaries. This simple
rule can split abbreviations and decimal numbers. Neither mode performs
language-specific segmentation or guarantees intact grapheme clusters on
scalar fallback.

## Limits

Zero width, an unknown boundary mode or an invalid field name returns
`Invalid`. A missing document or
text field returns `Missing`. Width above 65,536 bytes, either delimiter above
64 bytes, or more than 512 KiB of text across all values of the requested
field returns `Limit`. All values share the weight cache and budgets below.

For `m` fitting matched tokens, selection sorts `2m` window boundaries and
scans them once. Optional boundary adjustment takes linear time in the
source bytes and constant extra space. The scorer caches weights by
spelling, allowing 262,144 segment
lookups and 16 MiB of encoded posting lists for segments with deletions.
A shared budget of 16,777,216 units covers token passes, lookup keys and
[Tantivy slop](../search/phrases.md#limits) ordering, position merges and path traversal.
Each pass charges the token count plus normalized bytes. Phrase length,
regex length and overlapping grams can increase the charge. Each segment
lookup charges the field and term lengths in bytes. Exhaustion returns
`Limit`. The usual query and analyzer limits also apply.

## Search with highlighted fields

Use `tallyho.search_highlighted(index, query, fields)` to show a preview
beside each result on a search page. For example, show the first match
in the title and the best passage in the body:

```blood
let query = tallyho.Query { clauses: [tallyho.Clause { text: "fox" }], limit: 10 }
let fields: Vec<tallyho.HighlightField> = [
    tallyho.HighlightField { field: "title", mode: "snippet", width: 80 },
    tallyho.HighlightField { field: "body", boundary: "sentence" },
]
let page = tallyho.search_highlighted(index, query, fields)?
```

`HighlightedPage` has the same `generation`, exact `total` and hit order
as `search`. Each `HighlightedHit` contains the original `hit` (`id` and
`score`) and a `highlights` vector in request order. For the example,
`row.highlights[0].snippet` holds the title and `row.highlights[1].passage`
holds the body. Each `Highlight` also names its `field`.

- **Missing field:** both options are `None`. The slot stays in place.
- **Present field:** only the requested option is `Some`, even for an
  empty value or a preview with no marks. A body containing `fox & owl`
  gives `html` of `<mark>fox</mark> &amp; owl` and `text` of `fox & owl`.
  Use `html` only in HTML element content. The renderer escapes source
  text inside and outside the fixed `<mark>` tags.
- **Empty page:** the hit vector is empty. A zero limit still counts
  matches and validates field access.

### Field options

Request 1–16 distinct fields. On typed indexes each must be declared
as indexed, stored `Text`, including when the page is empty. A private
indexed field can match a query but cannot be projected. Schemaless
indexes accept a valid name even if no document contains it.

`width` defaults to 160 UTF-8 bytes before escaping and markup.
`value_index` starts at zero within the field. Span offsets count bytes
in the returned `text` and exclude the end.

- `mode: "passage"` (default) uses [best passage](#selection) selection.
  `boundary` accepts `"scalar"` (default), `"word"` or `"sentence"`.
  Ties favor the earliest value, then the earliest window. Passage
  scores have no effect on hit order.
- `mode: "snippet"` uses the [first-match preview](../analysis/analysis.md#rendering-a-preview)
  with `"scalar"` boundaries. It can show part of a long matching token.

Both modes use the field analyzer and positive query leaves. A phrase
that matches only across [repeated values](../fields/text-options.md#repeated-text-fields) contributes
no marks. A matching empty raw token can select its value without a
visible mark: searching for `""` in raw values `["x", ""]` selects value 1
with empty text, HTML and spans in both modes. If no value qualifies, the
preview starts at the beginning of the first value.

### Cost and limits

The function calls `search` once. For a nonempty page it builds a separate
highlight plan once, selects each field's query variants and compiles its
analyzer. It reads each returned record once, groups interleaved values
and caches live passage weights by field and spelling across hits. The
ordinary search, analyzer and matcher limits still apply.

An empty list, duplicate or invalid name, inaccessible field, unknown mode,
unsupported boundary or zero width returns `Invalid`. More than 16 fields,
a name over 1,024 bytes, a width over 65,536 bytes or exceeding any shared
page limit returns `Limit`. The call fails as a whole.

| Shared projection limit | What counts |
| --- | --- |
| 16,384 slots | Returned hits × requested fields, including missing fields |
| 64 MiB record data | Decoded IDs, stored strings, text and tag names and values, number names and eight bytes per number |
| 512 KiB source | All values of requested fields, even after the first snippet match |
| 8 MiB preview data | Repeated field names, excerpt text, HTML and 16 bytes per span, before serialization |
| 262,144 segment probes and 16 MiB postings | [Passage weight lookups](#limits) across all fields and hits |
| 16,777,216 work units | Field scans, value and clause counts, analyzer candidates and byte budgets, matcher setup, token passes and lookup keys |

The work limit also covers single-value snippets. Regex matchers are
compiled per nonempty token stream and charged 1,024 setup units per
pattern plus planned operand size. Fuzzy setup charges the operand size.
Only positive clauses applicable to that field spend matcher work.
[Tantivy slop](../search/phrases.md#tantivy-phrase-slop) reuses the order of the posting lists for each
field while hits stay in the same segment. Preparing that order, merging
positions and tracing matches across all values spend the same page
budget. Reduce the page size or request fewer fields if it runs out.
