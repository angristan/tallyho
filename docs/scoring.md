# BM25 scoring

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
grams at one position can each contribute. See [analysis](analysis.md).

For [text options](text-options.md), `index_option: "basic"` on a field or
on a `term` or `raw_term` clause sets matching term `tf` to 1. A field with
`fieldnorms: false` uses `dl = 1` regardless of `tantivy_norms`. Neither
setting changes `N`, `df` or `avgdl`.

For [indexed JSON strings](json-scoring.md), `@scored_term` and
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

Only `tantivy_f32` uses [`idf_log`](../tallyho/scoring.blood) for IDF.
It targets the rounding of the [Arm `logf` algorithm](../THIRD_PARTY_NOTICES.md#arm-optimized-routines)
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
The [0.16 comparison at 10,000 hits](benchmarks/parity-016.md#scoring-options-at-10000-hits)
varies statistics and precision separately. Matching both reduced
strict reversals, but the collectors still chose different IDs at ties.

For an unfiltered union of optional terms in named fields, the
[single-precision collector](../tallyho/precision_union.blood) visits
every posting. It can reuse complete BM25 contributions for common
lengths and frequencies. Multiple terms need a score and one membership
bit per row in the current segment. A single term goes straight to the
heap. The [0.16 traversal replay](benchmarks/parity-016.md#why-addition-order-matters)
reproduces all the score differences on two ordered corpora by changing
the addition order. The [0.15 audit](benchmarks/parity-015.md#one-reversal-in-the-last-scoring-window)
shows another pair of hits changing places in the last scoring window.
The [0.14 comparison](benchmarks/parity-014.md#complete-rankings) covers
IDF rounding and [the earlier study](benchmarks/performance-012.md#where-tantivy-rankings-differ)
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
unrounded totals even with all three flags enabled. In the [ticket comparison](benchmarks/performance-09.md#why-a-native-merge-changes-ticket-rankings),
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
[`regex_phrase` clauses](regex-phrase.md) with BM25. Tantivy 0.26.2
uses the number of matching starts at zero slop. Tallyho uses matching
starts for ordered phrases and the [merge count](regex-phrase.md#tantivy-slop)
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
