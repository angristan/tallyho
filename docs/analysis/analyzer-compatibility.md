# Analyzer compatibility

## Choosing a stemmer

Set `Analyzer.language` or `Tokenizer.language`. A non-`simple` analyzer
language also sets the tokenizer language. If both specify non-`simple`
languages, they must agree or analysis returns `Invalid`. Reindex when
changing the effective language.

Built-in stemming runs after casing, folding and stopword
filtering. For another order, leave both languages at `simple` and place
`.Stem` in [ordered filters](analysis.md#per-token-filters). Stemming preserves the
original byte span and position.

- `simple` skips built-in stemming.
- `en` and `fr` use light suffix rules. English `running` and `runs` become
  `run`; French `chevaux` becomes `cheval`. These rules cover common endings
  and can conflate unrelated words or miss irregular forms.
- For Tantivy-style stemming, choose the matching Snowball implementation:

| Language | `language` or `.Stem` argument |
| --- | --- |
| [English](../../tallyho/analysis/english_snowball.blood) | `en_snowball` |
| [French](../../tallyho/analysis/french_snowball.blood) | `fr_snowball` |
| [German](../../tallyho/analysis/german_snowball.blood) | `de_snowball` |
| [Spanish](../../tallyho/analysis/spanish_snowball.blood) | `es_snowball` |
| [Italian](../../tallyho/analysis/italian_snowball.blood) | `it_snowball` |

### German analysis

```sh
echo '{"text":"Häuser Straßen schneller","analyzer":{"language":"de_snowball"}}' | th analyze-tokens
```

With default lowercasing, the terms are `haus`, `strass` and `schnell`.
Classic German Snowball expands `ß` to `ss`
before measuring suffix regions and folds `ä`, `ö` and `ü` after stripping
endings. It leaves spellings such as `ae` distinct from `ä`.

Setting `tokenizer.lowercase` to `false` preserves case before stemming.
The classic algorithm uses uppercase
`U` and `Y` as consonant markers and converts even literal instances back
to lowercase: `HÄUSER` becomes `HÄuSER`.

### Spanish analysis

```sh
echo '{"text":"Hablándoselo pingüinos","analyzer":{"language":"es_snowball"}}' | th analyze-tokens
```

The terms are `habl` and `pingüin`.
With `lowercase: false`, `CASAS` stays `CASAS` and `Casas` becomes `Cas`.

The Spanish stemmer targets `Filter.stemmer("Spanish")` in tantivy-py 0.26.2.
The [classic rules](https://snowballstem.org/algorithms/spanish/stemmer.html)
distinguish `educación` → `educ` from `educacion` → `educacion`.
They remove lowercase acute accents at the end of stemming and preserve
`ñ` and `ü`. ASCII folding before stemming can change the suffix that
matches. Combining marks are not normalized by the stemmer.

### Italian analysis

Classic Italian converts lowercase acute vowels to grave vowels before
stemming. Even with `lowercase: false`, its final pass converts literal
`I` and `U` to lowercase: `QUADRI` becomes `QuADRi`.

## Stopword presets

Stemming alone enables no stopwords. Call `with_stopwords` after choosing
the [tokenizer](tokenizer.md) settings:

```blood
let config = Tokenizer { language: "fr_snowball", stopwords: ["Exemple"] }
let french = with_stopwords(config, "fr")?
let analyzer = Analyzer { tokenizer: .Some(move french) }
```

The [presets](../../tallyho/analysis/stopwords.blood) contain these distinct entries
before folding or adding custom words:

| Code | Language | Words |
| --- | --- | ---: |
| `da` | Danish | 94 |
| `de` | German | 231 |
| `en` | English | 33 |
| `es` | Spanish | 308 |
| `fi` | Finnish | 229 |
| `fr` | French | 154 |
| `hu` | Hungarian | 198 |
| `it` | Italian | 279 |
| `nl` | Dutch | 101 |
| `no` | Norwegian | 172 |
| `pt` | Portuguese | 203 |
| `ru` | Russian | 159 |
| `sv` | Swedish | 114 |

All presets accept `language: "simple"`. English and French also accept
their matching light stemmer. English, French, German, Spanish and Italian accept
their matching [Snowball stemmer](#choosing-a-stemmer). An unknown
preset or conflicting tokenizer language returns `.Invalid`. The helper
leaves the input unchanged.

The helper normalizes custom and preset words using the configured casing
and ASCII folding, then sorts and deduplicates them. With `lowercase: false`,
`the` leaves `The` intact. Folding French `à` also filters `a`. Filtering
runs before stemming and leaves position gaps. Both the input and final
list must fit 1,024 entries of at most 256 bytes each (`.Limit`); an empty
word before or after normalization returns `.Invalid`.

Only the expanded `Tokenizer.stopwords` list is stored. Reopening an index
uses that list without consulting a preset. Changing the effective set
requires reindexing.

For literal matching after another transformation, use the
[ordered `.StopWords` stage](analysis.md#per-token-filters). It takes a list of words.

## Appending to an index

Use the same analyzer for every batch. Writers compare the default analyzer and each [field override](field-analysis.md).
Preserve the distinction between an inherited analyzer and an explicit
declaration. With the [extensions that select a tokenizer](analysis.md#analysis-order),
omission and `Tokenizer {}` are equivalent. Otherwise omission selects legacy analysis.
[Compatibility checks](../../tallyho/analysis/analysis.blood) compare tokenizer kind,
effective language, lowercase and folding flags, byte cutoff, regex pattern,
normalized stopword and compound sets, analyzed synonym mappings and
exact shingle width. Order and duplicates in either set are immaterial.
The [compound rule](filter-tokens.md#choosing-a-compound-rule) must match.
Omitting `tantivy_compounds` and setting it to false are equivalent.
Default splitting compares dictionary entries after tokenizer casing;
greedy splitting compares literal entries. Gram lengths matter
for `ngram` and [`edge_ngram`](tokenizer.md#index-word-prefixes).
`prefix_only` changes `ngram` behavior. Reordering equivalent mappings or
stopwords leaves the original manifest declaration in place.

Filter order and arguments matter. Each ordered stop list compares as a
literal set. Phrase rules compare by normalized source and target, so
reordering rules and repeating an equivalent rule are safe. Appending
with a different target or stage order fails with `Invalid`.

## Validation

The [differential test](../../tests/analyzer_conformance.py) compares token
text with Tantivy Python 0.26.2. The binding exposes spellings only.
The test checks Tallyho's positions and UTF-8 byte ranges against the
original input. With whitespace tokenization, the generated cases passed
with lowercase both enabled and disabled:

| Language | Words per mode |
| --- | ---: |
| English | 8,448 |
| French | 16,318 |
| German | 60,103 |
| Spanish | 118,032 |
| Italian | 56,097 |

The release CLI also matched the German stemmer in tantivy-py 0.26.2
on token text for 122,298 distinct whitespace tokens with lowercasing both enabled and disabled. The sample included
German inflections, generated suffix combinations and mixed Unicode text.
Positions and byte ranges were checked against the input independently.

`--filters` also checks 18 ordered chains, all 13 stopword presets and
seven default and 17 greedy compound cases. The chains exercise all six stages, including
cutoffs around multibyte characters and stopwords before and after stemming.
Phrase aliases use independent expected spellings, positions and source
slices in both declaration orders. The binding has no equivalent phrase
replacement or token shingle filter.

The preset checks cover all 2,275 entries using whitespace tokenization.
They also compare survivors across the union of lists and uppercase variants.
French removes both `cela` and `celà` and keeps `est`, `été` and `son`
without folding. The comparison cannot detect upstream entries absent
from every sample.

The greedy comparisons cover whole words, failed prefixes, literal case
and overlapping dictionaries in both orders. Four cases each exercise
all 1,092 strings of length one through six over `a`, `b` and `猫`.
Native tests check byte offsets, positions, work limits and replay.

Run `python3 -ISB tests/analyzer_conformance.py "$TH" --binding "$SITE_PACKAGES" --filters --stress`
with the CLI path and a trusted directory containing the pinned binding.
Omit `--stress` to skip seeded words or `--filters` to skip the additional filter checks.
Other tokenizers, filter combinations and Unicode inputs can still differ.
