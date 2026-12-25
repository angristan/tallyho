# BM25 scoring

An exact term scores once per matching field. For a phrase, sum the IDF
of its words (including repeats) and use the [phrase count](phrases.md)
as `tf`. Multiply each field score by the clause boost.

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

## Tantivy comparisons

Two independent `Query` flags default to `false`:

- `tantivy_stats: true` uses every physical row in each segment with at
  least one live row. Missing fields add to `N` with zero tokens. Deleted
  and superseded rows contribute to `N`, token totals and dictionary
  `df` until their segment loses its last live row or compaction removes
  them. Results still include only live rows. Compaction can change scores
  on a new snapshot. `field_stats` and `term_stats` keep reporting live data.
- `tantivy_norms: true` uses `tantivy_norm(tokens)` for `dl` only.
  `avgdl` always uses unrounded totals. In `tests/tantivy.py` the switch
  is `--tantivy-norms`. `tests/conformance.py` enables both flags.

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

## Other contributions

Prefixes, fuzzy terms, regexes and phrase prefixes of one or two words
contribute the boost once per matching field, regardless of how many
spellings match. Longer phrase prefixes score the complete words with
BM25 once the suffix qualifies. Term sets, regex phrases and matching
ID, tag, existence, range and `all` clauses contribute the boost once
per row. A blank query or filters alone give a base score of zero.

`Query.decay` multiplies the accepted base score by
`1 + amplitude * 2^(-age / half_life)`. The default amplitude is zero.
Use a numeric `field`, a finite nonnegative amplitude and a finite positive
`half_life` (default 1) in the same units as `now` (default 0). Age is the
difference between `now` and the largest timestamp, clamped to zero for
future values. The scorer computes the integer difference before converting
to `f64`. A missing field value leaves the score unchanged.
