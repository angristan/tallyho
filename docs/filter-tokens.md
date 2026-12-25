# Compound words and shingles

Set `Analyzer.compounds` to split words and `Analyzer.shingle_width` to
index fixed windows of adjacent tokens. Either filter works alone. Both
apply to indexing, query analysis and replay, including [field overrides](field-analysis.md).

```blood
let analyzer = Analyzer {
    tokenizer: .Some(Tokenizer { stopwords: ["the"] }),
    compounds: ["rain", "coat"],
    synonyms: [Field { name: "coat", value: "jacket" }],
    shingle_width: .Some(2),
}
let items = analyze_tokens("Blue RAINCOAT the dry wool", analyzer)?
```

| Indexed spelling | Position | `position_length` | Source bytes |
| --- | ---: | ---: | --- |
| `blue rain` | 0 | 2 | `[0, 9)` |
| `rain jacket` | 1 | 2 | `[5, 13)` |
| `dry wool` | 4 | 2 | `[18, 26)` |

The [tokenizer](tokenizer.md#filter-order) removes `the` before splitting.
`RAINCOAT` becomes `rain`, `coat`, then the synonym replaces `coat`.
The gap at position 3 prevents `jacket dry`. Each complete window adds
one term to BM25 length. Here the length is 3 and the position extent is 6.

## Configuring an analyzer

Use `simple`, `whitespace` or `regex`. Omitting the tokenizer selects
`Tokenizer {}` when either filter is active. Raw and character gram
tokenizers return `Invalid`.

- `compounds: []` disables splitting. Supply up to 1,024 nonempty literal
  entries of at most 256 UTF-8 bytes each, including duplicates. Use
  language `simple` and disable ASCII folding and ordered filters.
  By default, `lowercase` applies to both dictionary and input. With
  `lowercase: false`, `Raincoat` stays whole for the dictionary above.
  Tokens over 256 bytes after case handling pass through unsplit.
  Stopwords are checked only on the incoming token, so a part can itself
  be a stopword.
- `shingle_width: .None` disables shingles. Choose one width from 2 to 4.
  Only complete windows survive. A short run yields nothing. Windows
  never cross gaps, repeated values or JSON strings. Shingles alone allow
  stemming and folding.

Both filters replace their inputs. To keep originals alongside parts or
windows in application code, use the standalone helpers below.

### Choosing a compound rule

By default the analyzer and `split_compounds` choose the longest prefix
that permits a complete split into at least two words. To use Tantivy
0.26.2's greedy rule, set `tantivy_compounds: .Some(true)` in Blood or
`"tantivy_compounds": true` in JSON. Supply a nonempty dictionary with
the exact spellings expected **after** tokenization. For example, with
lowercasing enabled, use `rain` to match the start of `RAINCOAT`.

The greedy rule takes the longest matching prefix at each step. If any
suffix fails, the whole incoming token survives. A dictionary entry
matching the whole token also wins. Dictionary order never breaks ties.

| Input | Dictionary | Default | Greedy |
| --- | --- | --- | --- |
| `abc` | `a`, `ab`, `bc` | `a`, `bc` | `abc` |
| `abc` | `a`, `ab`, `bc`, `c` | `ab`, `c` | `ab`, `c` |
| `abc` | `a`, `bc`, `abc` | `a`, `bc` | `abc` |

Both rules use the source byte ranges and position shifts described below.
Changing the rule requires reindexing. Older readers reject indexes
that enable greedy splitting.

### Work limits

The [tokenizer limits](tokenizer.md#limits-and-errors) apply before
shingling. Each extra split part consumes another candidate. A separate
16 MiB budget covers all prefix lengths tried during splitting and all
joined shingle bytes, including spaces. Failed greedy splits still pay for
every attempted prefix. Repeated values share this budget
per field; indexed JSON strings share it across roots in a document.
Query planning shares 16 MiB across operands and field alternatives,
including discarded ones. It also charges each dictionary entry’s byte
length plus one per analysis. Exhaustion returns `Limit`.

## Standalone helpers

Call `split_compounds` and `shingles` on the `Vec<Token>` returned by
`tokenize`. These calls leave the index configuration unchanged.

For example, an application can keep the title in `Document.text` and
add each adjacent pair as a tag before submitting the document:

```blood
let source = "Raincoat sale"
let items = tokenize(source, Tokenizer {})?
let parts = split_compounds(source, items, ["rain", "coat"], false)?
let doc = Document { id: "1", text: [Field { name: "title", value: source.clone() }] }
for pair in shingles(parts, 2, false)? {
    doc.tags.push(Field { name: "pair", value: pair.text.clone() })
}
```

The `pair` values are `rain coat` and `coat sale`. Use the same dictionary
and tokenization when building tag filters. Tags store the strings alone;
keep the returned tokens if you need offsets or positions.

## `split_compounds(source, items, dictionary, preserve_original)`

Pass the original `str` and a `Vec<str>` of 1–1,024 nonempty words, each
at most 256 UTF-8 bytes. Matching uses the default tokenizer's Unicode
lowercase operation. Duplicates count toward the input limit.

A split must cover the entire token with at least two words. At each step
the longest prefix that allows a complete split wins, independent of
dictionary order. For `abcde` with `abcd`, `abc`, `ab`, `cde` and `de`,
the result is `abc`, `de`. Unmatched tokens and tokens longer than 256
bytes after lowercasing pass through unchanged.

Use unstemmed tokens with ASCII folding disabled. Each token must equal
its source slice or the lowercase version of that slice. A mismatch or
invalid UTF-8 boundary returns `Invalid`. Parts are lowercase. The filter
counts source scalars to recover byte offsets: `K` occupies three source
bytes even though `k` occupies one. It performs no Unicode normalization.

Parts occupy consecutive positions starting at the original position.
Later positions shift by the number of extra parts, retaining gaps.
With `preserve_original: true`, the original comes first and spans all
its parts via `position_length`. Use `false` when feeding shingles.

## `shingles(items, width, preserve_original)`

Choose a `u64` width from 2 through 4. Each sliding window of consecutive
positions produces one token joined with single spaces. A gap breaks the
window. The shingle starts at the first token's position and byte offset,
ends at the last token's exclusive byte end, and has `position_length`
equal to the width. With `preserve_original: true`, each original appears
before any shingle starting there, including originals with no full window.

## Standalone helper bounds

Both functions require nonempty token text, nonempty ordered byte spans
without overlap, strictly increasing positions and `position_length == 1`.
Stacked alternatives and overlapping character grams return `Invalid`.

Each call allows up to 262,144 tokens and 16 MiB of token text on each
side, including preserved originals. Compound splitting also limits the
source to 16 MiB and charges each candidate prefix length against a shared
16 MiB search budget, including rejected candidates. Exceeding a budget
or overflowing a shifted position returns `Limit` without partial results.
