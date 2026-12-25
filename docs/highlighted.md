# Search with highlighted fields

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

## Field options

Request 1–16 distinct fields. On typed indexes each must be declared
as indexed, stored `Text`, including when the page is empty. A private
indexed field can match a query but cannot be projected. Schemaless
indexes accept a valid name even if no document contains it.

`width` defaults to 160 UTF-8 bytes before escaping and markup.
`value_index` starts at zero within the field. Span offsets count bytes
in the returned `text` and exclude the end.

- `mode: "passage"` (default) uses [best passage](passages.md) selection.
  `boundary` accepts `"scalar"` (default), `"word"` or `"sentence"`.
  Ties favor the earliest value, then the earliest window. Passage
  scores have no effect on hit order.
- `mode: "snippet"` uses the [first-match preview](analysis.md#rendering-a-preview)
  with `"scalar"` boundaries. It can show part of a long matching token.

Both modes use the field analyzer and positive query leaves. A phrase
that matches only across [repeated values](repeated-text.md) contributes
no marks. A matching empty raw token can select its value without a
visible mark: searching for `""` in raw values `["x", ""]` selects value 1
with empty text, HTML and spans in both modes. If no value qualifies, the
preview starts at the beginning of the first value.

## Cost and limits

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
| 262,144 segment probes and 16 MiB postings | [Passage weight lookups](passages.md#limits) across all fields and hits |
| 16,777,216 work units | Field scans, value and clause counts, analyzer candidates and byte budgets, matcher setup, token passes and lookup keys |

The work limit also covers single-value snippets. Regex matchers are
compiled per nonempty token stream and charged 1,024 setup units per
pattern plus planned operand size. Fuzzy setup charges the operand size.
Only positive clauses applicable to that field spend matcher work.
[Tantivy slop](slop.md) reuses the order of the posting lists for each
field while hits stay in the same segment. Preparing that order, merging
positions and tracing matches across all values spend the same page
budget. Reduce the page size or request fewer fields if it runs out.
