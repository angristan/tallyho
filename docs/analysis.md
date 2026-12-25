# Text analysis and snippets

`analyze(text, analyzer)` returns indexed spellings in token order.
`analyze_tokens(text, analyzer)` also retains original UTF-8 byte spans and
zero-based positions. `Analyzer {}` uses the legacy tokenizer: each run of
Unicode letters and numbers becomes a lowercase token. Punctuation,
underscores and combining marks split runs. The default performs no accent
folding or Unicode normalization.

Typed indexes can [override the analyzer per field](field-analysis.md).
Set `Analyzer.tokenizer` to `.Some(config)` to use a [configured
tokenizer](tokenizer.md) for indexing, query analysis and stored text replay.
Filters can leave gaps and ngrams can share a position. The index stores both
the emitted token count for BM25 and the position extent for checking
postings. Extent is zero for no tokens, otherwise the greatest emitted
`position + position_length`. Ordinary tokens span one position; a
[shingle](filter-tokens.md) spans its full width.
For example, removing `the` from `the red the fox` yields positions
1 and 3, length 2 and extent 4. A phrase analyzed from that text uses offsets
0 and 2.

Use `language: "en"` or `"fr"` for light suffix stemming. For example, English
`running` and `runs` become `run`; French `chevaux` becomes `cheval`. These
rules cover common endings and can conflate unrelated words or miss irregular
forms. For Tantivy-style stemming, select [`en_snowball`, `fr_snowball`,
`de_snowball`, `es_snowball` or `it_snowball`](analyzer-compatibility.md). Stemming alone keeps all positions.
Add [stopword presets](stopwords.md) separately. A non-`simple` analyzer language
also sets the tokenizer language. Conflicting non-`simple` languages raise
`Invalid`.

For [repeated text](repeated-text.md), analysis restarts at each value.
Positions in the index include a separator between values. For example,
`["red", "fox"]` indexes positions 0 and 2. [JSON strings](typed-json-design.md)
have independent positions by default. To allow a phrase to span strings
at the same path, enable [shared positions](json-lexical.md#positions-across-strings).

[Ordered filters](ordered-filters.md) run after the tokenizer settings.
Phrase aliases run after single-token synonyms and before shingles. For
example, replacing `São Paulo` with `sp` lets a query for `sp` highlight
both original words. Each repeated value and JSON string starts a fresh
phrase match.

Each single-token synonym maps `name` to a canonical `value`. The tokenizer and ordered
filters analyze each side independently before compound splitting. At run
time, replacements apply **after splitting and before shingling**. A rule
for `coat` can therefore match part of `raincoat`. Here is a rule
for stemmed text:

```blood
let analyzer = Analyzer {
    language: "en",
    synonyms: [Field { name: "jog", value: "run" }],
}
```

With this configuration, `Jogging`, `runs` and `run` share one posting list.
Use the same analyzer for every batch. Each side must be nonempty
and yield exactly one token before splitting. Multiple aliases may share a target. Conflicting targets, chains and cycles
fail with `Invalid`. Identity mappings have no effect. The limits are 256
pairs and 256 UTF-8 bytes per side. To bound expansion, each analysis call
can emit at most 16 MiB of synonym replacements. Exceeding a limit returns
`Limit`.

## Rendering a preview

`snippet(index, id, field, query, width)` reads the selected document's text
field. In formats 9–11 the field must be [indexed and stored](field-capabilities-design.md).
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
the [passage token work budget](passages.md#limits) of 16,777,216 units.
Exhausting it returns `Limit`.

`spans` contains sorted half-open byte ranges relative to `Snippet.text`.
Touching or overlapping highlights merge. `html` escapes the excerpt
and wraps each span in `<mark>`. Escaping
and markup can increase its byte length. Use it in HTML element content only.

The preview highlights positive text clauses for the requested field,
including the field's own analysis of unqualified clauses. Prefix, fuzzy,
whole-term regex and text range matches highlight the original spans of
matching indexed terms. Ordered phrases highlight the earliest sequence for each
matching start. Slop allows extra positions beyond the query offsets; skipped
tokens stay unmarked. [Tantivy slop](slop.md) highlights the selected match
paths. A phrase must match within one value to produce highlights, even
when search can match it across values. Filters and negative clauses add
no marks. A preview does not check
whether the document satisfies the entire query.
