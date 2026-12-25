# Analyzer compatibility

Choose the Snowball stemmer that matches the text:

| Language | `language` or `.Stem` argument |
| --- | --- |
| [English](../tallyho/english_snowball.blood) | `en_snowball` |
| [French](../tallyho/french_snowball.blood) | `fr_snowball` |
| [German](../tallyho/german_snowball.blood) | `de_snowball` |
| [Spanish](../tallyho/spanish_snowball.blood) | `es_snowball` |
| [Italian](../tallyho/italian_snowball.blood) | `it_snowball` |

`en` and `fr` select the original [light suffix rules](analysis.md).
`simple` skips built-in stemming. Changing the effective language requires
reindexing.

Set `Analyzer.language` or `Tokenizer.language`. If both are non-`simple`,
they must agree. Built-in stemming runs after casing, folding and stopword
filtering. For another order, leave both languages at `simple` and place
`.Stem` in [ordered filters](ordered-filters.md). Stemming preserves the
original byte span and position. The 13 [stopword presets](stopwords.md)
are independent of stemming.

Classic Italian converts lowercase acute vowels to grave vowels before
stemming. Even with `lowercase: false`, its final pass converts literal
`I` and `U` to lowercase: `QUADRI` becomes `QuADRi`.

## Appending to an index

Writers compare the default analyzer and each [field override](field-analysis.md).
Preserve the distinction between an inherited analyzer and an explicit
declaration. With ordered filters, phrase aliases or
[compounds or shingles](filter-tokens.md), an omitted tokenizer and `Tokenizer {}`
are equivalent. Otherwise omission selects legacy analysis.
[Compatibility checks](../tallyho/index.blood) compare tokenizer kind,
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

The [differential test](../tests/analyzer_conformance.py) compares token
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

`--filters` also checks 18 ordered chains, all 13 stopword presets and
seven default and 17 greedy compound cases. The chains exercise all six stages, including
cutoffs around multibyte characters and stopwords before and after stemming.
Phrase aliases use independent expected spellings, positions and source
slices in both declaration orders. The binding has no equivalent phrase
replacement or token shingle filter.

The greedy comparisons cover whole words, failed prefixes, literal case
and overlapping dictionaries in both orders. Four cases each exercise
all 1,092 strings of length one through six over `a`, `b` and `猫`.
Native tests check byte offsets, positions, work limits and replay.

Run `python3 -ISB tests/analyzer_conformance.py "$TH" --binding "$SITE_PACKAGES" --filters --stress`
with the CLI path and a trusted directory containing the pinned binding.
Omit `--stress` to skip seeded words or `--filters` to skip the additional filter checks.
Other tokenizers, filter combinations and Unicode inputs can still differ.
