# Best matching passage

Call `tallyho.best_passage(index, request)` with a `tallyho.PassageRequest`
to select one excerpt from a stored text field. The existing
[`snippet`](analysis.md#rendering-a-preview) API still centers on the first match.
For search across conversations, [index individual exchanges](conversations.md)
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

The [snippet matching rules](analysis.md#rendering-a-preview) apply. The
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
[Tantivy slop](slop.md#limits) ordering, position merges and path traversal.
Each pass charges the token count plus normalized bytes. Phrase length,
regex length and overlapping grams can increase the charge. Each segment
lookup charges the field and term lengths in bytes. Exhaustion returns
`Limit`. The usual query and analyzer limits also apply.
