# Best matching passage

Call `tallyho.best_passage(index, request)` with a `tallyho.PassageRequest`
to select one excerpt from a stored text field. The existing
[`snippet`](analysis.md#rendering-a-preview) API still centers on the first match.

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
The excerpt can cut through context words but preserves Unicode scalars.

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

## Limits

Zero width or an invalid field name returns `Invalid`. A missing document or
text field returns `Missing`. Width above 65,536 bytes, either delimiter above
64 bytes, or more than 512 KiB of text across all values of the requested
field returns `Limit`. All values share the weight cache and budgets below.

For `m` fitting matched tokens, selection sorts `2m` window boundaries and
scans them once. It caches weights by spelling, allowing 262,144 segment
lookups and 16 MiB of encoded posting lists for segments with deletions.
A shared budget of 16,777,216 units covers token passes and lookup keys.
Each pass charges the token count plus normalized bytes. Phrase length,
regex length and overlapping grams can increase the charge. Each segment
lookup charges the field and term lengths in bytes. Exhaustion returns
`Limit`. The usual query and analyzer limits also apply.
