# BM25 and score adjustments

For ordinary text, an exact term scores once per matching field. For a
phrase, sum the IDF of its words (including repeats) and use the
[phrase count](phrases.md) as `tf`. Multiply each field score by the
clause boost.

```
idf(word) = ln(1 + (N - df + 0.5) / (df + 0.5))
avgdl = total field tokens / N
norm = 1.2 * (0.25 + 0.75 * dl / avgdl)
score = idf * (tf * 2.2 / (tf + norm))
```

By default, `N` counts live documents with the field, including empty
fields. `df` counts live documents containing that word in the field,
even in segments missing other phrase words. Filters leave both counts
unchanged. `dl` counts emitted tokens, so gaps add no length and several
grams at one position can each contribute. See [analysis](../analysis/analysis.md).

For [text options](../fields/text-options.md), `index_option: "basic"` on a field or
on a `term` or `raw_term` clause sets matching term `tf` to 1. A field with
`fieldnorms: false` uses `dl = 1` regardless of `tantivy_norms`. Neither
setting changes `N`, `df` or `avgdl`.

For [indexed JSON strings](../fields/json-lexical.md#rank-json-strings-with-bm25), `@scored_term` and
`@scored_phrase` use the same formula with `dl = 1`. Frequencies are
specific to the path, while `avgdl` covers the entire JSON field.
Other JSON predicates contribute the clause boost once per matching row.

## Tantivy comparisons

Three independent `Query` flags control corpus statistics, length
normalization and arithmetic. All are off by default:

- `tantivy_stats: true` uses every physical row in each segment with at
  least one live row. Missing fields add to `N` with zero tokens. Deleted
  and superseded rows contribute to `N`, token totals and dictionary
  `df` until their segment loses its last live row or compaction removes
  them. Results still include only live rows. Compaction can change scores
  on a new snapshot. `field_stats` and `term_stats` keep reporting live data.
- `tantivy_norms: true` uses `tantivy_norm(tokens)` for `dl` only.
  `avgdl` always uses unrounded totals. In `tests/tantivy.py` the switch
  is `--tantivy-norms`. `tests/conformance.py` enables both flags.
- `tantivy_f32: true` computes BM25 in single precision for flat,
  unboosted `term`, `raw_term`, `phrase` and `raw_phrase` queries.
  Tags, ranges and ID masks still apply. Other clause types, query
  trees, field weighting and decay return `Invalid`. Tallyho skips
  competitive pruning and specialized intersections in this mode.
  It widens each final score to `f64` for the usual hit API.
  Use 0.12 or later on every query executor. The 0.11 CLI silently
  ignores this field, including for queries that 0.12 rejects.

Single precision changes more than the final rounding. Tallyho converts
token and document counts before division, sums `ln(1 + x)` values in
phrase order, computes `(idf * 2.2) * (tf / (tf + norm))`, and rounds
each addition in query order. An IDF can round to zero on a very common
term. Membership still includes that term's hits.

Only `tantivy_f32` uses [`idf_log`](../../tallyho/search/scoring.blood) for IDF.
It targets the rounding of the [Arm `logf` algorithm](../../THIRD_PARTY_NOTICES.md#arm-optimized-routines)
used on some Linux systems. It reduces the input to one of 16 intervals,
evaluates a polynomial in double precision and rounds to `f32`. Earlier
versions rounded a double-precision logarithm directly. Default `f64`
scoring is unchanged.

Last-bit differences can still break a tie or change which hits make
the page. Tallyho computes interval centers and their logarithms at
runtime, and platform `logf` implementations vary. Even with identical
IDFs, Tantivy's buffered union can reorder terms as scorers finish. Its
top-only collector can also accumulate in a different order from its
counted collector. Tallyho keeps stable-ID tie breaking in every mode.
The [0.16 comparison at 10,000 hits](../benchmarks/parity-016.md#scoring-options-at-10000-hits)
varies statistics and precision separately. Matching both reduced
strict reversals, but the collectors still chose different IDs at ties.

For an unfiltered union of optional terms in named fields, the
[single-precision collector](../../tallyho/search/precision_union.blood) visits
every posting. It can reuse complete BM25 contributions for common
lengths and frequencies. Multiple terms need a score and one membership
bit per row in the current segment. A single term goes straight to the
heap. The [0.16 traversal replay](../benchmarks/parity-016.md#why-addition-order-matters)
reproduces all the score differences on two ordered corpora by changing
the addition order. The [0.15 audit](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-015.md#one-reversal-in-the-last-scoring-window)
shows another pair of hits changing places in the last scoring window.
The [0.14 comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-014.md#complete-rankings) covers
IDF rounding and [the earlier study](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-012.md#where-tantivy-rankings-differ)
measures the cost of this mode.

Tantivy stores a one-byte fieldnorm. Its 256 decoded lengths start at zero
and advance by one through 40. The step then doubles every eight entries.
Round down to the largest representable length: 1,024 and 1,047 both score
as 984, while 1,048 starts the next bucket. The last bucket starts at
2,013,265,944. Tallyho also maps larger `u64` inputs to that bucket.

Equal term frequencies in one bucket can tie. With different frequencies,
rounding can reverse the order of two hits. In `tests/tantivy.py`, compare
strict reversals on the full synthetic corpus separately from shared IDs
at the top-k cutoff, where ties can change membership. Matching fieldnorms
alone does not guarantee identical scores: floating-point precision and
the documents included in field statistics also matter.

After a merge involving deletions, Tantivy 0.26.2 can estimate token
totals from the surviving rows' rounded field norms. Tallyho keeps
unrounded totals even with all three flags enabled. In the [ticket comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-09.md#why-a-native-merge-changes-ticket-rankings),
the compacted indexes agreed on the top 20 after breaking ties by ID,
but the difference in average field length changed deeper rankings.

## Other contributions

Prefixes, fuzzy terms, regexes and phrase prefixes of one or two words
contribute the boost once per matching field, regardless of how many
spellings match. Longer phrase prefixes score the complete words with
BM25 once the suffix qualifies. By default, term sets, regex phrases and matching
ID, tag, existence, range and `all` clauses contribute the boost once
per row. A blank query or filters alone give a base score of zero.

Set `tantivy_regex_phrase: true` on the **query** to score ordinary
[`regex_phrase` clauses](phrases.md#regex-phrases) with BM25. Tantivy 0.26.2
uses the number of matching starts at zero slop. Tallyho uses matching
starts for ordered phrases and the [merge count](phrases.md#tantivy-slop)
for positive Tantivy slop. Both modes sum the IDF of the
literal pattern strings, including repeats. For example, `be.*` matches
`bee` and `bear`, but its `df` is zero unless the index contains the
literal term `be.*`. The clause boost multiplies the result. This option
works independently of `tantivy_stats` and `tantivy_norms` and leaves
ordered matching, slop and expansion limits unchanged.

`Query.decay` multiplies the accepted base score by
`1 + amplitude * 2^(-age / half_life)`. The default amplitude is zero.
Use a numeric `field`, a finite nonnegative amplitude and a finite positive
`half_life` (default 1) in the same units as `now` (default 0). Age is the
difference between `now` and the largest timestamp, clamped to zero for
future values. The scorer computes the integer difference before converting
to `f64`. A missing field value leaves the score unchanged.

## BM25 for exact typed terms

Use `typed_scored_term` when the rarity of an exact value should influence ranking.
For example, to add the score for edition 7 to the score for `fox`:

```blood
let query = Query { clauses: [
    Clause { field: "title", text: "fox" },
    typed_scored_term(schema, "edition", .I64(7))?,
] }
let page = search(index, query)?
```

Both leaves are optional. A row matching both receives their sum. Set the
edition clause's `occur` to `"must"` to require it. `typed_clause` still
gives scalar matches a constant score of 1, and `typed_filter` still
requires a match with a score of 0. Clause boosts apply as usual.

### Parsing and JSON

`ParseOptions { score_exact: true }` enables the same behavior for literals
in `parse_typed`, `parse_index` and their lenient versions. The default is
`false`. For example, pass this JSON to `th parse-index ROOT`:

```json
{"text":"title:fox OR edition:7 OR label:\"New York\"","options":{"score_exact":true}}
```

The returned query can go directly to `th search ROOT`. The two scalar
clauses use these forms (defaults omitted):

```json
[
  {"kind":"scored_number","field":"edition","numbers":[7]},
  {"kind":"scored_tag","field":"label","text":"New York"}
]
```

`scored_number` takes one encoded signed key for I64, U64, F64, Bool or
Date. `scored_tag` takes the exact key for Keyword, Ip or Bytes. Use the
builder or parser to encode unsigned and floating-point values, dates,
addresses and bytes. Matching follows Tallyho's existing typed keys, including
millisecond dates and a single key for both floating-point zeros. Both forms
require an indexed field of the appropriate kind in a typed snapshot.

`edition:[7 TO 7]` remains a range with a constant score. The parser also
leaves comparisons, sets, existence tests, keyword expansions, facets, JSON
and text unchanged. The builder rejects unsupported kinds.

### Statistics and limits

Each matching document contributes once to document frequency and uses
term frequency 1. Average field length counts **all values**, including
duplicates. Keyword uses the number of values in the row as its length,
as in Tantivy raw text with the `basic` index option. All other supported
types use row length 1. For example, `[7, 7]` and `[7]` score equally
for integer 7 in the same snapshot. `["x", "x"]` scores below `["x"]`
for Keyword `x`.

- By default the population includes live rows containing the field.
- `query.tantivy_stats = true` includes every row of each segment with
  at least one live row. Missing fields add to the population with zero
  values. Replaced and deleted rows still contribute values and document
  frequencies until their segment disappears or is compacted. Only live
  rows can match.
- `query.tantivy_norms = true` applies Tantivy's field length quantization
  to Keyword. Set both flags for the comparison below. Parsing leaves
  these flags at their defaults.
- `search_combined` and `aggregate_tree_combined` pool the counts before
  computing weights. `explain` reports the encoded clause and its boosted
  contribution independently of pagination.

Each ranked exact clause scans row metadata for statistics and again for
matches. Membership-only requests skip the statistics pass. There is no
index format change. Exact scans share the 10,000,000-unit query budget
with JSON operations. Each pass charges rows and all entries in the row's
numeric or tag list (one unit plus one per 16 bytes of query field name).
Tag comparisons also charge the bytes compared for equal-sized values
until the first match. Statistics charge one extra unit per segment and
clause. Combined ranking reserves 256 bytes per active exact clause from
its accounting budget. Repeated clauses spend work separately. Exceeding
a budget returns `Limit`; the usual 256-clause and 65,536-byte key limits
also apply.

### Reproduce the comparison

```sh
blood test tallyho/query/exact_score_tests.blood --engine native --release
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/exact_score_conformance.py ./th --binding "$TANTIVY_PATH"
```

`TANTIVY_PATH` names a trusted directory containing the optional Tantivy
0.26.2 Python binding. The script uses synthetic data and temporary indexes.
It compares 16 queries across initial indexing, replacement, deletion and
compaction. It checks IDs, counts, scores, ranking up to ties and Tallyho
explanations. The comparison allows relative error `2e-5` or absolute
error `1e-6` for Tantivy's single-precision scores. Dates in the comparison
are aligned to whole seconds. Tantivy's higher-frequency text recording
options for raw fields are outside this comparison.

## Weight scores by a numeric field

Set `Query.weight_by_field` to the name of a fast `I64`, `U64` or `F64` field.
For example, to rank matches for “red” using a popularity signal:

```json
{
  "clauses": [{"field": "body", "text": "red"}],
  "weight_by_field": "votes",
  "limit": 10
}
```

The field can be fast-only. Tallyho checks the typed schema even on empty
indexes, count requests and zero-size pages. An undeclared, non-fast or
unsupported field (including `Date` and `Bool`) or a schemaless index yields
`Invalid`. Names longer than 1024 bytes yield `Limit`.

Tallyho uses the first value in document order. For `[6, 14]`, the multiplier
is 3. Missing, zero and negative first values leave the score unchanged.
The field changes ranking only: a match with a base score of zero still
scores zero. Use an explicit `{"kind":"all"}` clause for a unit base score.

```
weight_factor = log2(2 + max(first_value, 0))
score = (base * decay_factor) * weight_factor
```

`explain` reports `weight_factor` alongside the existing base and decay
factor. Clause and node contributions stay unweighted. Omitting the option
preserves the original query and explanation JSON. A nonfinite final score
fails a ranked request with `Invalid`. Membership-only requests skip scoring.

### Execution

The planner resolves the field type once. Ranking reads one packed column
value, decodes its numeric key and applies the factor before heap admission
or cursor comparison. A field sort retains its usual precedence. Custom
scoring callbacks receive the weighted score. Grouped hits and `multi_collect`
share the same score calculation; a ranked tree can still collect winners
when the page limit is zero. Ranked shard reduction checks both the query
and the selected numeric type.

Weighted queries skip competitive block pruning because the lexical upper
bounds omit the multiplier. An ordered term union must also inspect later
matches, since equal base scores can have different weights.

### Checking compatibility

```sh
blood test tallyho/search/weight_tests.blood --engine native --release
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/weight_conformance.py ./th --binding "$TANTIVY_PATH"
```

The optional comparison calls `Searcher.search(weight_by_field=...)` in a
separate Python process using the supplied tantivy-py 0.26.2 site-packages
directory. It compares all-query and BM25 scores by ID and rank with a
relative tolerance of `3e-6`, allowing different tie orders. Tallyho uses
f64 throughout. The binding can round close scores together or return
infinity for large finite weights such as `1e100`; Tallyho can represent
that multiplier and checks the final product for overflow. Python has no
role in native scoring.
