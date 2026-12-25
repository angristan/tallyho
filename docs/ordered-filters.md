# Ordered filters and phrase aliases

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

## Per-token filters

[Tokenizer settings](tokenizer.md#filter-order) run first, including any
stemming. Omitting the tokenizer with either extension selects `Tokenizer {}`,
which already lowercases. To start with unchanged whitespace-delimited
tokens, set `kind: "whitespace", lowercase: false`.

| Stage | Effect on the current spelling |
| --- | --- |
| `.Lowercase` | Lowercase each scalar; `İ` expands to `i` plus U+0307. |
| `.AsciiFold` | Apply [Tantivy-style mappings](../tallyho/ascii_token.blood), including `Œ` → `OE` and `１２３` → `123`. Unlisted scalars, including combining marks, survive. |
| `.AlphaNumOnly` | Keep a token if every byte is an ASCII letter or digit. The empty raw token passes. |
| `.RemoveLong(n)` | Keep fewer than `n` UTF-8 bytes. Zero removes everything. |
| `.StopWords(words)` | Drop exact matches. Entries are literal, including case and accents. |
| `.Stem(language)` | Apply a [supported stemmer](analyzer-compatibility.md). `simple` is invalid here. |

Each stage preserves source offsets and positions. For example, `éé` has
four bytes and fails `.RemoveLong(4)` until folding reduces it to `ee`.
Raw and gram tokenizers support per-token filters. Compound splitting
cannot be combined with a nonempty `filters` list.

## Phrase replacement

For `simple`, `whitespace` and `regex`, the analyzer can replace a sequence
of 2–8 tokens with one token. It applies compound splitting when enabled,
then ordinary [synonyms](analysis.md), then phrase aliases, then
[shingles](filter-tokens.md). Each source word and target must produce one
nonempty token through the stages preceding phrase replacement.

Scanning left to right, the analyzer chooses the longest complete match
at the current position. It consumes those tokens once and never scans
the replacement again. The replacement occupies one position and spans
the entire match. Later positions shift left by the number of excess
tokens consumed. Gaps block matches, as do boundaries between repeated
text values and between individual JSON strings.

## Limits and persistence

Use up to 16 stages, 1,024 total ordered stopword entries and 256 phrase
rules. Each stopword and each source or target spelling is limited to 256
UTF-8 bytes. The same byte limit applies to normalized phrase spellings.
A filter stage costs one unit plus the current byte length. Phrase lookups
and replacements also spend the stream's 16,777,216-unit filter budget.
Repeated values share a field budget; indexed JSON strings share a document
budget. Exceeding a limit returns `Limit`.

[Append checks](analyzer-compatibility.md#appending-to-an-index) preserve
stage order, compare each stop list as a set and compare normalized phrase
rules independently of declaration order. Conflicting targets for one
normalized source return `Invalid`. Layouts 8–11 use required frame bit
`0x1000` for these extensions and retain the original declarations.
