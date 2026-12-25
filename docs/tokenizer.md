# Configurable tokenization

`tokenize(text, tokenizer)` returns a `Vec<Token>` or a Tallyho `Error`.
It stops after the tokenizer filters below. `Tokenizer {}` produces the
same words as `analyze(text, Analyzer {})` within the limits below.

```blood
let config = Tokenizer { ascii_folding: true, stopwords: ["the"], language: "en" }
let items = tokenize("Café the foxes", config)?
```

| `text` | `start` | `end` | `position` | `position_length` |
| --- | ---: | ---: | ---: | ---: |
| `cafe` | 0 | 5 | 0 | 1 |
| `fox` | 10 | 15 | 2 | 1 |

Use `text[item.start..item.end]` to recover the original spelling. Offsets
count UTF-8 bytes from zero and exclude the end. Positions start at zero
before filtering, so removing `the` leaves a gap. Each token occupies one
position, even if its spelling changes length.

## Use the tokenizer in an index

```blood
let analyzer = Analyzer { tokenizer: .Some(config) }
let batch = Batch { analyzer: analyzer.clone(), documents: docs }
let indexed = analyze_tokens("Café the foxes", analyzer)?
```

`analyze_tokens` then applies [ordered filters](ordered-filters.md) or
splits [compounds](filter-tokens.md), followed by single-token [synonyms](analysis.md),
phrase aliases and [shingles](filter-tokens.md) when configured.
When variable-length grams normalize to the same spelling at one position, it keeps only the
first occurrence. Different spellings at that position each count toward
field length. `analyze` returns just the indexed spellings.

Use `index_analyzer(index)` for the default and
[`field_analyzer(index, name)`](field-analysis.md) for a specific field.
See [append compatibility](analyzer-compatibility.md#appending-to-an-index).
An omitted tokenizer uses legacy limits unless ordered filters,
compounds, phrase aliases or shingles are active. Legacy replay allows more candidates and up to 32 MiB of output
for lowercase expansion.

## Choose a `kind`

- `"simple"` (default): split into runs of Unicode letters and numbers.
  Underscores, punctuation and combining marks split runs.
- `"raw"`: take the entire input, including whitespace. An empty string
  emits one token `""` at position 0 with byte span `[0, 0)`. It counts
  toward field length and frequency. A missing value emits nothing.
  Set `lowercase: false` to preserve case.
- `"raw_nonempty"`: like `"raw"`, but skip empty input. Older raw indexes
  that skipped empty values keep that behavior on append and compaction.
- `"whitespace"`: split at Unicode whitespace and retain punctuation.
- `"ngram"`: slide over Unicode scalars in the entire input, including
  separators. At each start, emit lengths `min_gram` through `max_gram`
  (defaults 2 and 3) in ascending order, skipping lengths that do not fit.
  For `abcd`, positions are `0: ab, abc`, `1: bc, bcd`, `2: cd`.
  Set `prefix_only: true` to emit only the grams starting at zero.
- `"edge_ngram"`: split words as in `"simple"`, then emit prefixes of
  each word from `min_gram` through `max_gram` Unicode scalars (defaults
  2 and 3). All prefixes of a word share one position. A short word or
  a word whose prefixes are all filtered out leaves a gap.
- `"regex"`: set `pattern` to a nonempty Blood regex. Each nonempty,
  non-overlapping match in the original input supplies a token. For example,
  `[A-Z]+` selects uppercase ASCII runs before lowercasing. Empty matches
  consume no position. A match that cuts through a UTF-8 scalar fails with
  `Invalid`.

## Index word prefixes

```blood
let config = Tokenizer { kind: "edge_ngram", min_gram: 2, max_gram: 3 }
let items = tokenize("Été à Paris", config)?
```

| Position | Prefixes | Original UTF-8 byte spans |
| ---: | --- | --- |
| 0 | `ét`, `été` | `[0, 3)`, `[0, 5)` |
| 2 | `pa`, `par` | `[9, 11)`, `[9, 12)` |

This applies Tantivy-style prefix n-grams separately to each word.
Tantivy's prefix-only n-gram tokenizer on the entire input starts only
at byte zero. Use `ngram` with `prefix_only: true` for that behavior.

Filters apply to each prefix independently. With the example configuration,
the indexed field length is four and the position extent is three.
A `raw_term` query for `par` highlights `Par` in `Paris`. An analyzed
query also generates prefixes. Each side of a synonym must yield exactly
one filtered token before deduplication, so `pa` qualifies and `par` does
not. If two prefixes end up with the same spelling at one position, the
index keeps the shorter prefix's span and counts that spelling once.

## Filter order

1. `max_token_bytes` drops spans longer than this many original bytes.
   Zero (default) disables this filter.
2. `lowercase` (default `true`) applies Blood's scalar lowercase mapping.
3. `ascii_folding` (default `false`) maps common accented Latin letters
   and expansions such as `œ` → `oe`, `æ` → `ae` and `ß` → `ss`. It drops
   combining marks U+0300–U+036F within a span and leaves unlisted characters
   unchanged. Splitting happens first, so folding cannot rejoin split runs.
4. Drop nonempty spans that fold to nothing and members of `stopwords`
   (default `[]`). Each entry is one literal token and receives the same
   lowercase and folding steps. Duplicates have no additional effect.
   [`with_stopwords(config, "en")`](stopwords.md) merges one of 13
   presets with custom entries before indexing.
5. `language` defaults to `"simple"` (no stemming). `"en"` and `"fr"` use
   the [light suffix rules](analysis.md). Use [`"en_snowball"`, `"fr_snowball"`,
   `"de_snowball"`, `"es_snowball"` or `"it_snowball"`](analyzer-compatibility.md) for Snowball stemming.
   Stemmers receive the spelling left by earlier filters. For
   `edge_ngram`, each surviving prefix reaches the stemmer separately.

`tokenize` stops here. In an analyzer, `.RemoveLong(n)` checks the current
spelling and drops tokens of exactly `n` bytes too. `.AsciiFold` preserves
combining marks, and `.StopWords` uses literal entries. See the
[ordered filter reference](ordered-filters.md) for examples.

## Limits and errors

A call accepts up to 16 MiB of input and 262,144 candidate tokens. The sum
of candidate byte lengths, counting overlaps and discarded tokens, and the
sum of emitted text lengths each have a separate 16 MiB limit. Regex input
has a smaller limit of 8,192 bytes because the matcher collects all spans
before filtering. Patterns may contain up to 256 bytes. Supply at most
1,024 nonempty stopwords of up to 256 bytes each. Gram lengths must satisfy
`1 <= min_gram <= max_gram <= 256`.

Each edge prefix consumes one candidate and its original byte length.
A word shorter than `min_gram` consumes one candidate and its byte length
even though it emits nothing. [Repeated text values](repeated-text.md)
share the field budget. Indexed [JSON strings](typed-json-design.md#limits)
share analysis budgets across roots in a document.

Exceeding a size or work limit returns `Limit` without partial results.
Unknown kinds or languages, empty stopwords, zero or reversed gram ranges,
and missing or rejected regex patterns return `Invalid`. Use `pattern`
only with `"regex"`. `prefix_only: true` affects only `"ngram"`. For
compatibility with existing indexes, regex tokenizers ignore the flag
both during analysis and when comparing declarations. Other kinds reject it.
