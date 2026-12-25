# German analysis

Set `language` to `de_snowball` on the analyzer or its tokenizer to use
classic German Snowball stemming. Existing language declarations keep their
behavior. Use the same analyzer for indexing and queries.

```sh
echo '{"text":"Häuser Straßen schneller","analyzer":{"language":"de_snowball"}}' | th analyze-tokens
```

With default lowercasing, the terms are `haus`, `strass` and `schnell`.
Offsets refer to the original UTF-8 text. The stemmer expands `ß` to `ss`
before measuring suffix regions and folds `ä`, `ö` and `ü` after stripping
endings. It leaves spellings such as `ae` distinct from `ä`.

Lowercasing runs before stemming. Setting `tokenizer.lowercase` to `false`
preserves input case at that stage. The classic algorithm uses uppercase
`U` and `Y` as consonant markers and converts even literal instances back
to lowercase: `HÄUSER` becomes `HÄuSER`.

The compatibility target is the German stemmer in tantivy-py 0.26.2.
The release CLI matched its token text for 122,298 distinct whitespace
tokens with lowercasing both enabled and disabled. The sample included
German inflections, generated suffix combinations and mixed Unicode text.
Positions and byte ranges were checked against the input independently.
