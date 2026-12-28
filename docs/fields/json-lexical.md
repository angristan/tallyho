# Search tokens in indexed JSON strings

Use a [registered JSON field](json-fields.md#registered-json-fields) and a nonempty list
of decoded keys. For `{"items":[{"name":"Red fox"}]}`, the query
`meta:["items","name"]@prefix:"fo"` matches the second token. Arrays
add no key. By default, `["a.b"]` and `["a","b"]` select different paths.

Pass `(schema, name, keys, …)` to each helper. It returns one `Clause`.
The examples use the same path in `parse_typed` and `parse_index`.

| Selector after `meta:["items","name"]` | Helper and remaining arguments |
| --- | --- |
| `@term:"fox"` | `typed_json_term(text)` |
| `@scored_term:"fox"` | `typed_json_scored_term(text)` |
| `@text:"red fox"` | `typed_json_text(text)` |
| `@scored_phrase:"red fox"` | `typed_json_scored_phrase(text)` |
| `@prefix:"fo"` | `typed_json_prefix(text)` |
| `@regex:"f.x"` | `typed_json_regex(pattern)` |
| `@fuzzy:"fxo"~1` | `typed_json_fuzzy(text, distance, transpose)` |
| `@fuzzy_prefix:"fo"~0` | `typed_json_fuzzy_prefix(text, distance, transpose)` |
| `@text_range:[ant TO goose}` | `typed_json_text_range(lower, upper, include_lower, include_upper)` |
| `@term_set:[fox "owl"]` | `typed_json_term_set(terms)` |

The field analyzer, or the snapshot default, must produce exactly one
token for each term, prefix, fuzzy operand, set member and supplied range
endpoint. A dropped stopword or a literal that splits into two tokens
invalidates that operand. `parse_index` checks this even on an
empty index. Use `@text:"red fox"` for a phrase or `@exact:"Red fox"`
for the whole decoded string.

Both `@text` and `@scored_phrase` accept a slop suffix. For example,
`meta:["items","name"]@text:"red fox"~2` allows two extra positions
in order. Set `ParseOptions.tantivy_slop: true` to also match `fox red`
in this example. The returned clause accepts [explicit positions](../search/phrases.md#query-positions)
in either mode.

- Quote single operands. Query escapes are `\"` and `\\`. A regex matches
  a whole indexed token. The pattern bypasses analysis, so use the case
  and spelling found in the index.
- Fuzzy matching counts Unicode scalar edits. Omit the suffix for distance
  one, or specify `~0`, `~1` or `~2`. Adjacent swaps count as one edit;
  pass `transpose: false` through the helper to disable this. Fuzzy prefix
  allows any suffix after a matching prefix.
- Range endpoints use `Option<str>`. Order them by analyzed spelling.
  Brackets include an endpoint and braces exclude it. Use `*` or `.None`
  for one open end, or write a comparison such as `@text_range:>=fox`.
  One token must satisfy both bounds.
- Separate set members with spaces. Quote members containing punctuation.
  Any member can match. A set accepts 1–256 members in query text or
  1–1,024 through the API, totaling at most 65,536 bytes before analysis.

Use [scored terms and phrases](#rank-json-strings-with-bm25) for BM25 ranking.
All other selectors here contribute 1 per matching document before boosts.
Separate Boolean clauses can match different array elements or repeated
roots. By default a phrase must fit in one string. Numbers, booleans and nulls
produce no searchable string tokens.

## Positions across strings

Set `clause.tantivy_json_positions = .Some(true)` on a `Text` or
`ScoredPhrase` clause, including one returned by the parser. For
`th search` and `th explain`, use a Boolean on the enclosing clause:

```json
{"clauses":[{"kind":"json","field":"meta","tantivy_json_positions":true,"positions":[0,2],"json":{"Text":{"keys":["a"],"text":"red blue"}}}]}
```

This matches both `{"a":"red x blue"}` and `{"a":["red","blue"]}`.
The default (`.None`, omitted from JSON) and `.Some(false)` match only
the first. Other clause kinds reject the option.

For each document, Tallyho reads the projected strings in source order
at the exact field and key path, including arrays, duplicate keys and
repeated roots. The first base is zero. Add each token's local position
to its string's base. Advance the base by the string's stored extent
(the greatest emitted token end, or zero) plus one. An empty or fully
filtered string therefore advances it by one. Other paths and non-string
values leave it unchanged. For example, `["red",1,"blue"]` gives positions
`[0,2]`, while `["red","","blue"]` gives `[0,3]`.

The option works independently of query offsets, [slop](../search/phrases.md#tantivy-phrase-slop) and
[score statistics](#statistics). It requires no reindexing.
See the [Tantivy comparison](../testing/json-conformance.md#positive-slop-and-value-boundaries)
for the exact phrases tested.

## Rank JSON strings with BM25

Replace `@term` with `@scored_term` or `@text` with `@scored_phrase`
to rank the same matching documents by BM25.

```sh
th query-typed INDEX 'meta:["x"]@scored_term:"red"'
th query-typed INDEX 'meta:["x"]@scored_phrase:"red red"~1'
```

In Blood, call `typed_json_scored_term(schema, "meta", ["x"], "red")`
or `typed_json_scored_phrase(schema, "meta", ["x"], "red red")`.
Set `slop` to 1 on the returned clause for the second example. The corresponding
`JsonPredicate` variants are `ScoredTerm` and `ScoredPhrase`.

### Frequency

The analyzer must emit 1–1,024 tokens for a phrase. A one-token phrase
scores like a term. Both count every matching token at the path across array elements,
duplicate keys and repeated roots in the document.

For longer phrases, the default `tf` sums [ordered starts](../search/phrases.md)
across individual strings at the path.
Starts can overlap. Several endings for one start count once.
For example, with ordinary word tokenization,
`{"x":["red red red","red"]}` gives `red` a frequency of four and
`red red` a frequency of two, even with slop 1.

With [`tantivy_json_positions`](#positions-across-strings),
the matcher counts starts across the path. For example, `["red","red","red"]`
gives `red red` two starts at offsets `[0,2]` and none at `[0,1]` with zero slop.

Slop defaults to zero. Use `~1` through `~1024` to allow extra positions
across an ordered phrase. Set [Clause.positions](../search/phrases.md#query-positions)
to override analyzer gaps. With positive slop, `tantivy_slop: true`
counts [merged position pairs](../search/phrases.md#tantivy-phrase-slop) and limits slop to 255 for
three or more analyzed words. For example, `red red` with
slop 1 can then match a single `red`. See [limits](json-fields.md#limits)
for operand sizes and [query work](#query-work) for scan costs.

### Statistics

Use the [BM25 formula](../search/scoring.md) with **document length fixed at 1**.
`tantivy_norms` therefore has no effect on JSON scores. Multiply the
result by the clause boost.

- **Document frequency** counts each document containing the word at
  the requested path once, even if other phrase words are absent. Sum
  the word IDFs in phrase order, including repeats. `explain` preserves
  the analyzed sequence.
- **Average length** divides the field total across all paths by `N`.
  Each emitted string token, number, Boolean and [inferred date](json-compatibility.md#dates)
  contributes one. An integer stored in two domains still counts once.
  Nulls and containers add nothing.
- By default, `N` counts live documents with the field, including an
  empty object. Only live rows contribute to the total and frequencies.
  Filters leave the statistics unchanged.

During ranking, Tallyho shares document frequencies across clauses for
each field, path and word. It computes the BM25 weight once per scored
clause with nonzero boost and reuses it across segments. Two phrases
with the same distinct words can have different weights because each
repetition contributes its own IDF.

Set `Query.tantivy_stats = true` to use all physical rows in segments
with at least one live row. Missing fields add one to `N` with zero length.
Deleted and superseded rows contribute to statistics but cannot appear
as hits. Compaction can change scores when you reload the snapshot.

The [Tantivy comparison](../testing/json-conformance.md#compare-json-string-scores-with-tantivy) covers terms and
both adjacent and gapped exact phrases. The [local scoring tests](../../tallyho/json/json_scoring_tests.blood)
also check ordered slop, boosts, explanations and projection fallback.
See the [position tests](../../tallyho/json/json_positions_tests.blood) for
explicit offsets and opt-in slop.

## Snapshot postings

When opening a snapshot, Tallyho tries to build [in-memory postings](../../tallyho/json/json_postings.blood)
for indexed JSON in formats 10 and 11. Fast-only fields have no tokens.
Each field, path and token identifies a list of live rows with occurrence
counts, plus a physical document frequency for [score comparisons](#statistics).

- Terms and one-token phrases use the counts directly.
- For longer phrases, a missing word rules out the segment. Otherwise
  Tallyho visits the shortest live list and checks positions in each
  candidate's projected strings, even for a repeated word like `red red`.
- A [term set](../../tallyho/json/json_set.blood) merges the lists for distinct
  analyzed spellings. A heap holds one pending row per nonempty list.
  Overlapping lists emit a row only once, in segment row order. For
  `explain`, Tallyho seeks the requested row in each list until one matches.

The snapshot allows **64 MiB of estimated storage** (at most **32 MiB per
segment**) and **134,217,728 build work units**. A failed build discards
that segment's entire cache and restores its storage allowance. Work
already spent stays charged. A later segment can still fit.

## Query work

Uncached segments scan the projection. These scans count occurrences for
ranking, check positions for phrases and binary-search the sorted set for
membership. Ranking can also scan for document frequency once per
distinct field, path and word. For multiword phrases with positive
[Tantivy slop](../search/phrases.md#tantivy-phrase-slop), matching separately needs each distinct word's
physical document frequency at the path, even for `@text`. Each such
clause reads these counts from postings or scans the uncached segment
for them before matching rows.

Statistics, BM25 weights, lookups, seeks, hit visits and scans share the [10 million
work units](json-fields.md#limits) across clauses and segments.
A [weight calculation](../../tallyho/json/json_scoring.blood) costs one unit plus
the UTF-8 byte length of each analyzed word, charged per occurrence in
the clause, once across all segments. For example, the [budget test](../../tallyho/json/json_posting_budget_tests.blood)
for `red red`, `red fox` and `red` charges two document frequency lookups
and 20 units for five three-byte words, even though `red fox` has no hits.

A set merge charges each heap step, including duplicate rows. During a
token scan each string costs one unit and each token costs one plus its
UTF-8 byte length, multiplied by one plus the pattern byte length for
regexes, by `2 × distance + 1` for fuzzy matches, by two for ranges, or by
the binary search cost for sets. [Phrase scans](../../tallyho/json/json_query.blood)
charge separately for string visits, temporary slots, token comparisons
and positional checks. Preparing the slop merge order and merging positions
consume the same budget. With shared positions, every string visit is
charged and the temporary position lists span the path for one row.
Exceeding the budget returns `Error.Limit`,
so a scan can fail where a cached lookup succeeds.
