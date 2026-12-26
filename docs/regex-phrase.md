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
bytes. By default, matching documents score the clause's boost once.
Set `tantivy_regex_phrase: true` on the enclosing query for
[BM25 scoring](scoring.md#other-contributions).
The ordered matcher accepts up to 1,024 extra positions.

## Tantivy slop

Set `tantivy_slop: true` on the clause to use the [Tantivy position
merge](slop.md) with positive slop. For example:

```json
{"kind":"regex_phrase","field":"title","terms":["r.*","fox(es)?"],"slop":2,"tantivy_slop":true}
```

This also matches `fox red`. With `positions: [0, 2]` and `slop: 1`,
`red fox` qualifies because the gap may shrink by one. Zero slop keeps
exact matching. Two slots allow slop up to 1,024; longer phrases allow 255.

The merge processes slots by increasing number of distinct matching rows
in the segment, breaking ties in query order. Each row counts once per
slot even if several spellings match. The merge count supplies the frequency
when `tantivy_regex_phrase` is enabled. Otherwise the boost still applies once.

Highlights follow completed merge paths, including every matching gram at
a selected slot and position. A [repeated field](repeated-text.md) can
match across values. Snippets and passages merge each value separately
and show only local matches.

## Expansion limits

In each segment the phrase can expand to 1,024 dictionary entries across
all slots. Repeated patterns consume the
budget each time: two patterns matching 512 terms each use the entire budget.
A larger expansion returns `Limit` before decoding postings. A slot with
no terms ends the search in that segment.

Each segment permits 16,777,216 regex tests over at most 256 MiB of term
text across the slots. When a pattern has a required literal prefix, the
reader seeks to that prefix. Only terms passed to the matcher consume the
test and byte budgets. Seeking and checking where the prefix ends are free.
The [prefix rules](expansion.md) also apply to ordinary regex queries.

Each segment has a separate allowance of 33,554,432 units of posting work.
Each slot pays the [posting list cost](slop.md#limits) for each expansion,
including repeats. This covers expanded positions in dictionary lists
for both ordered and Tantivy matching.

The matcher merges each slot's postings by row, sorts and deduplicates
positions, then intersects them with the surviving starts in ordered mode.
Ordered matching keeps the first and current slots. Positive Tantivy slop
keeps all slot unions and uses the [slop work limits](slop.md#limits).
Previews compute the segment order once per cached clause and can trace
up to 2,097,152 matching token indices across slots per value.
The expansion limit bounds
the number of terms, while a common term can still occur in every row.
