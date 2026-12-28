# Text analysis and snippets

Use `analyze(text, analyzer)` to see the spellings an index stores, in
token order. Use `analyze_tokens(text, analyzer)` to inspect positions
and original UTF-8 byte spans as well. Indexing, query analysis and stored
text replay use the same analyzer. Typed indexes can
[override it per field](field-analysis.md).

`Analyzer {}` uses the legacy tokenizer. It lowercases each run of Unicode
letters and numbers. Punctuation, underscores and combining marks split
runs. The default performs no accent folding or Unicode normalization.

## Analysis order

1. [Split the text and apply tokenizer filters](tokenizer.md#filter-order).
   These settings control casing, folding, [stopwords and stemming](analyzer-compatibility.md).
2. Apply [ordered filters](#ordered-filters-and-phrase-aliases) or
   [split compounds](filter-tokens.md#choosing-a-compound-rule).
3. Replace [single-token synonyms](#single-token-synonyms), then
   [phrase aliases](#phrase-replacement).
4. Build [shingles](filter-tokens.md) from adjacent tokens.

Set `Analyzer.tokenizer` to `.Some(config)` to choose a tokenizer. If you
omit it, ordered filters, compounds, phrase aliases or shingles select
`Tokenizer {}` automatically. Otherwise legacy analysis applies. Legacy
replay allows more candidates than a [configured tokenizer](tokenizer.md#limits-and-errors)
and up to 32 MiB of output for lowercase expansion.

## Positions and field length

Positions start at zero. Filters can leave gaps and n-grams can share a position.
The index stores both the emitted token count for BM25 and the position extent for checking
postings. Extent is zero for no tokens, otherwise the greatest emitted
`position + position_length`. Ordinary tokens span one position; a
[shingle](filter-tokens.md) spans its full width.
For example, removing `the` from `the red the fox` yields positions
1 and 3, length 2 and extent 4. A phrase analyzed from that text uses offsets
0 and 2.

For [repeated text](../fields/text-options.md#repeated-text-fields), analysis restarts at each value.
Positions in the index include a separator between values. For example,
`["red", "fox"]` indexes positions 0 and 2. [JSON strings](../fields/json-fields.md#registered-json-fields)
have independent positions by default. To allow a phrase to span strings
at one exact path in a JSON token predicate, enable [shared positions](../fields/json-lexical.md#positions-across-strings).

## Single-token synonyms

Map each alias (`name`) to a canonical spelling (`value`). For example,
to index several forms of a verb together, use the
[light English stemmer](analyzer-compatibility.md#choosing-a-stemmer)
and map the stem `jog` to `run`:

```blood
let analyzer = Analyzer {
    language: "en",
    synonyms: [Field { name: "jog", value: "run" }],
}
```

With this configuration, `Jogging`, `runs` and `run` share one posting list.

The tokenizer and ordered filters analyze each side independently. Each
side must be nonempty and yield exactly one token before compound splitting.
At run time, synonyms apply after splitting, so a rule for `coat` can match
part of `raincoat`.

Multiple aliases may share a target. Identity mappings have no effect.
Conflicting targets, chains and cycles fail with `Invalid`. The limits are 256
pairs and 256 UTF-8 bytes per side. To bound expansion, each analysis call
can emit at most 16 MiB of synonym replacements. Exceeding a limit returns
`Limit`.

## Ordered filters and phrase aliases

Use `Analyzer.filters` when the order of transformations matters. For
example, fold accents before checking for ASCII letters and digits to keep
`Café` as `cafe`. Reversing those stages drops the token.

```blood
let places = Analyzer {
    tokenizer: .Some(Tokenizer { lowercase: false }),
    filters: [.Lowercase, .AsciiFold, .AlphaNumOnly, .StopWords(["de"])],
    phrase_synonyms: [
        PhraseSynonym { words: ["São", "Paulo"], value: "SP" },
        PhraseSynonym { words: ["São", "Paulo", "Centro"], value: "Cidade" },
    ],
}
let items = analyze_tokens("São–Paulo Centro de São Paulo", places)?
```

The result is `cidade` at position 0 and `sp` at position 2. The first
token covers the original UTF-8 bytes of `São–Paulo Centro`, including
the dash. The removed `de` leaves a gap.

### Per-token filters

The [tokenizer filters](tokenizer.md#filter-order) run first, including any
stemming. The example disables the tokenizer's default lowercasing so
`.Lowercase` controls when it happens. To start with unchanged
whitespace-delimited tokens, set `kind: "whitespace", lowercase: false`.

| Stage | Effect on the current spelling |
| --- | --- |
| `.Lowercase` | Lowercase each scalar; `İ` expands to `i` plus U+0307. |
| `.AsciiFold` | Apply [Tantivy-style mappings](../../tallyho/analysis/ascii_token.blood), including `Œ` → `OE` and `１２３` → `123`. Unlisted scalars, including combining marks, survive. |
| `.AlphaNumOnly` | Keep a token if every byte is an ASCII letter or digit. The empty raw token passes. |
| `.RemoveLong(n)` | Keep fewer than `n` UTF-8 bytes. Zero removes everything. |
| `.StopWords(words)` | Drop exact matches. Entries are literal, including case and accents. |
| `.Stem(language)` | Apply a [supported stemmer](analyzer-compatibility.md#choosing-a-stemmer). `simple` is invalid here. |

Each stage preserves source offsets and positions. For example, `éé` has
four bytes and fails `.RemoveLong(4)` until folding reduces it to `ee`.
Raw and gram tokenizers support per-token filters. Compound splitting
cannot be combined with a nonempty `filters` list.

### Phrase replacement

For `simple`, `whitespace` and `regex`, the analyzer can replace a sequence
of 2–8 tokens with one token. Each source word and target must produce one
nonempty token through the preceding stages, including single-token synonyms.
Conflicting targets for one normalized source return `Invalid`.

Scanning left to right, the analyzer chooses the longest complete match
at the current position. It consumes those tokens once and never scans
the replacement again. The replacement occupies one position and spans
the entire match. Later positions shift left by the number of excess
tokens consumed. Gaps block matches, as do boundaries between repeated
text values and between individual JSON strings.

A query for `sp` can therefore highlight both words of `São Paulo`.

### Limits and persistence

Use up to 16 stages, 1,024 total ordered stopword entries and 256 phrase
rules. Each stopword and each source or target spelling is limited to 256
UTF-8 bytes. The same byte limit applies to normalized phrase spellings.
A filter stage costs one unit plus the current byte length. Phrase lookups
and replacements also spend the stream's 16,777,216-unit filter budget.
Repeated values share a field budget; indexed JSON strings share a document
budget. Exceeding a limit returns `Limit`.

Layouts 8–11 use required frame bit `0x1000` for ordered filters and phrase
aliases and retain the original declarations. See
[append checks](analyzer-compatibility.md#appending-to-an-index).

## Rendering a preview

`snippet(index, id, field, query, width)` reads the selected document's text
field. In formats 9–11 the field must be [indexed and stored](../fields/schema.md#field-capabilities).
`width` counts UTF-8 bytes in `Snippet.text`, from 1 to 65,536. Zero
returns `Invalid`, larger widths return `Limit`, and a missing document or
text field returns `Missing`. The window centers when possible on the first
match whose initial scalar fits. A narrow window can clip a word but always
ends on a scalar boundary.

For repeated fields, `snippet` analyzes values separately in input order.
It selects the first value with a visible highlight or a matching empty
raw token, falling back to the first value. `best_passage` selects the
highest-scoring passage, breaking ties in input order. Searching for the
empty token in raw values `["x", "", "y"]` selects value 1 in both APIs,
with empty text, HTML and spans. `value_index` counts
only values of the requested field, starting at zero. Repeated values share
the [passage token work budget](../results/passages.md#limits) of 16,777,216 units.
Exhausting it returns `Limit`.

`spans` contains sorted half-open byte ranges relative to `Snippet.text`.
Touching or overlapping highlights merge. `html` escapes the excerpt
and wraps each span in `<mark>`. Escaping and markup can increase its byte length. Use it in HTML element content only.

The preview highlights positive text clauses for the requested field,
including the field's own analysis of unqualified clauses. Prefix, fuzzy,
whole-term regex and text range matches highlight the original spans of
matching indexed terms. Ordered phrases highlight the earliest sequence for each
matching start. Slop allows extra positions beyond the query offsets; skipped
tokens stay unmarked. [Tantivy slop](../search/phrases.md#tantivy-phrase-slop) highlights the selected match
paths. A phrase must match within one value to produce highlights, even
when search can match it across values. Filters and negative clauses add
no marks. A preview does not check whether the document satisfies the entire query.
