# Configurable tokenization

`tokenize(text, tokenizer)` returns a `Vec<Token>` or a Tallyho `Error`.
It applies the filters below. `Tokenizer {}` produces the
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

`analyze_tokens` also applies [synonyms](analysis.md). When variable-length
grams normalize to the same spelling at one position, it keeps only the
first occurrence. Different spellings at that position each count toward
field length. `analyze` returns just the indexed spellings.

Use `index_analyzer(index)` for the default and
[`field_analyzer(index, name)`](field-analysis.md) for a specific field. Writers
compare effective languages, normalized stopword sets and synonym mappings.
Gram sizes affect compatibility only for `ngram`. An explicit `Tokenizer {}`
and an absent tokenizer are distinct configurations. Legacy replay allows
more candidates and up to 32 MiB of output for lowercase expansion.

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
- `"regex"`: set `pattern` to a nonempty Blood regex. Each nonempty,
  non-overlapping match in the original input supplies a token. For example,
  `[A-Z]+` selects uppercase ASCII runs before lowercasing. Empty matches
  consume no position. A match that cuts through a UTF-8 scalar fails with
  `Invalid`.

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
5. `language` defaults to `"simple"` (no stemming). `"en"` and `"fr"` use
   the [light suffix rules](analysis.md). These rules are case-sensitive.

## Limits and errors

A call accepts up to 16 MiB of input and 262,144 candidate tokens. The sum
of candidate byte lengths, counting overlaps and discarded tokens, and the
sum of emitted text lengths each have a separate 16 MiB limit. Regex input
has a smaller limit of 8,192 bytes because the matcher collects all spans
before filtering. Patterns may contain up to 256 bytes. Supply at most
1,024 nonempty stopwords of up to 256 bytes each. Gram lengths must satisfy
`1 <= min_gram <= max_gram <= 256`.

Exceeding a size or work limit returns `Limit` without partial results.
Unknown kinds or languages, empty stopwords, zero or reversed gram ranges,
and missing or rejected regex patterns return `Invalid`. Use `pattern`
only with `"regex"`. `prefix_only: true` affects only `"ngram"`. For
compatibility with existing indexes, regex tokenizers ignore the flag
both during analysis and when comparing declarations. Other kinds reject it.
