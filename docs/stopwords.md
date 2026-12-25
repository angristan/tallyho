# Stopword presets

Call `with_stopwords` after choosing the [tokenizer](tokenizer.md) settings:

```blood
let config = Tokenizer { language: "fr_snowball", stopwords: ["Exemple"] }
let french = with_stopwords(config, "fr")?
let analyzer = Analyzer { tokenizer: .Some(move french) }
```

The [presets](../tallyho/stopwords.blood) contain these distinct entries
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
their matching [Snowball stemmer](analyzer-compatibility.md). An unknown
preset or conflicting tokenizer language returns `.Invalid`. The helper
leaves the input unchanged. Choosing a stemmer alone enables no stopwords.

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
[ordered `.StopWords` stage](ordered-filters.md). It takes a list of words.

The [differential test](../tests/analyzer_conformance.py) checks all 2,275
entries with Tantivy Python 0.26.2 using whitespace tokenization. It also
compares survivors across the union of lists and uppercase variants.
French removes both `cela` and `celà` and keeps `est`, `été` and `son`
without folding. The comparison cannot detect upstream entries absent
from every sample.
