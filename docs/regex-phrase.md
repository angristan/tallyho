# Regex phrases

Use `regex_phrase` to match a sequence of whole indexed terms in one field.
Each entry in `terms` is a regular expression. Write patterns for the terms
the analyzer produces, including any case folding or stemming.

```json
{
  "kind": "regex_phrase",
  "field": "title",
  "terms": ["red|ruby", "fox(es)?"],
  "positions": [0, 2],
  "slop": 1
}
```

This matches `red quick fox` and `ruby very quick foxes`. It skips `red fox`
because the second term must be at least two positions after the first.
`infrared quick fox` also fails because `red|ruby` must match the entire term.

Omit `positions` or use `[]` for consecutive offsets. Explicit offsets start
at zero and increase strictly. Each step must cover at least the difference
between its offsets. `slop` allows extra positions across the whole phrase,
with zero requiring exact offsets. Filtered tokens still occupy positions.

As with [ordered phrases](phrases.md), overlapping starts count separately.
Several ways to finish one start count once. Snippets mark the earliest
complete path for each start, including matching grams at the same position.
An incomplete path adds no highlights.

Use a named field and 2–64 nonempty patterns totaling at most 65,536
bytes. Matching documents score the clause's boost once, as with `regex`.
The ordered matcher accepts up to 1,024 extra positions. The optional
Tantivy slop mode applies only to complete literal phrases.

## Expansion limits

In each segment the phrase can expand to 1,024 dictionary entries across
all slots. Repeated patterns consume the
budget each time: two patterns matching 512 terms each use the entire budget.
A larger expansion returns `Limit` before decoding postings. A slot with
no terms ends the search in that segment. Each segment permits 16,777,216
dictionary comparisons over at most 256 MiB of term text, and 33,554,432
units of posting work. Each slot
charges nine units per posting plus one per encoded byte, including
repeated expansions.

The matcher merges each slot's postings by row, sorts and deduplicates
positions, then intersects them with the surviving starts. Memory depends
on the postings for the first and current slots. The expansion limit bounds
the number of terms, while a common term can still occur in every row.
