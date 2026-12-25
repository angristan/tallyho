# Spanish analysis

Set `Analyzer.language` or `Tokenizer.language` to `es_snowball` to use
[classic Spanish Snowball](https://snowballstem.org/algorithms/spanish/stemmer.html).
If both specify a language other than `simple`, they must agree. Reindex
when changing the effective language. Existing declarations keep their meanings.

```sh
echo '{"text":"Hablándoselo pingüinos","analyzer":{"language":"es_snowball"}}' | th analyze-tokens
```

The terms are `habl` and `pingüin`. Positions and UTF-8 byte spans refer
to the source text. The tokenizer controls lowercasing before stemming.
With `lowercase: false`, `CASAS` stays `CASAS` and `Casas` becomes `Cas`.

The [native stemmer](../tallyho/spanish_snowball.blood) targets
`Filter.stemmer("Spanish")` in tantivy-py 0.26.2. The classic rules
distinguish `educación` → `educ` from `educacion` → `educacion`.
They remove lowercase acute accents at the end of stemming and preserve
`ñ` and `ü`. ASCII folding before stemming can change the suffix that
matches. Combining marks are not normalized by the stemmer.
