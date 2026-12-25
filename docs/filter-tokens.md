# Compound words and shingles

Call these Blood functions on the `Vec<Token>` returned by `tokenize`.
Both return `Vec<Token> fails { Error }`. They run only when called.
The indexer still uses the [configured analyzer](analysis.md).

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

## Bounds

Both functions require nonempty token text, nonempty ordered byte spans
without overlap, strictly increasing positions and `position_length == 1`.
Stacked alternatives and overlapping character grams return `Invalid`.

Each call allows up to 262,144 tokens and 16 MiB of token text on each
side, including preserved originals. Compound splitting also limits the
source to 16 MiB and charges each candidate prefix length against a shared
16 MiB search budget, including rejected candidates. Exceeding a budget
or overflowing a shifted position returns `Limit` without partial results.
