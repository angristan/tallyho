# Phrase matching

By default, words must appear in order. Count one match per starting
position in a field. For example, `red red red` contains two exact matches of `red red`. In
`red red blue`, both starts match `red blue` with slop 1. Several ways
to finish the same start still count once.

## Query positions

The default `slop` is zero. Ordered phrases allow up to 1,024 extra positions
across the sequence. With a configured tokenizer the planner subtracts the
first surviving position from every query position, retaining internal gaps
and equal offsets for overlapping grams. Otherwise offsets default to word
indices. Explicit `Clause.positions` override the inferred offsets: supply one
offset per word starting at zero, strictly increasing and below 16,777,216.
For `[0, 2]`, `red x fox` matches exactly and `red fox` is too close even with
positive ordered slop. See [Tantivy slop](#tantivy-phrase-slop) for the optional
alternative.

For [indexed JSON strings](../fields/json-lexical.md), set the offsets on the
enclosing clause for either `Text` or `ScoredPhrase`. For example:

```json
{"field":"meta","kind":"json","positions":[0,2],"json":{"Text":{"keys":["a"],"text":"red fox"}}}
```

With ordinary word tokenization this matches `{"a":"red x fox"}`.
By default each string starts its own sequence, so `{"a":["red","fox"]}` misses
even with slop. Set [`tantivy_json_positions`](../fields/json-lexical.md#positions-across-strings)
to true for the example to match both rows. JSON checks positions in
the projected strings. The [block lists](#ordered-matching) apply to ordinary text fields.

## Phrase prefixes

A one-word phrase prefix becomes a prefix. For longer inputs the matcher
finds starts of the complete words, then tests the final prefix within the
remaining slop. It allows up to 1,024 suffix terms per field and segment.
`"red fo"*` scores once per matching field at the clause boost.
`"quick red fo"*` scores all starts of `quick red` with BM25 in a qualifying
field, including starts followed by a different suffix.

## Regex phrases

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

Omit `positions` or use `[]` for consecutive offsets. The same
[offset and slop rules](#query-positions) apply to regex slots.
Filtered tokens still occupy positions. For each start, snippets mark
the earliest complete path, including matching grams at the same
position. An incomplete path adds no highlights.

Use a named field and 2–64 nonempty patterns totaling at most 65,536
bytes. By default, matching documents score the clause's boost once.
Set `tantivy_regex_phrase: true` on the enclosing query for
[BM25 scoring](scoring.md#other-contributions).

### Tantivy slop

Set `tantivy_slop: true` on the clause to use the [Tantivy position
merge](#tantivy-phrase-slop) with positive slop. For example:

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
a selected slot and position. A [repeated field](../fields/text-options.md#repeated-text-fields) can
match across values. Snippets and passages merge each value separately
and show only local matches.

### Expansion limits

In each segment the phrase can expand to 1,024 dictionary entries across
all slots. Repeated patterns consume the
budget each time: two patterns matching 512 terms each use the entire budget.
A larger expansion returns `Limit` before decoding postings. A slot with
no terms ends the search in that segment.

Each segment permits 16,777,216 regex tests over at most 256 MiB of term
text across the slots. When a pattern has a required literal prefix, the
reader seeks to that prefix. Only terms passed to the matcher consume the
test and byte budgets. Seeking and checking where the prefix ends are free.
The [prefix rules](term-matching.md#limiting-dictionary-expansion) also apply to ordinary regex queries.

Each segment has a separate allowance of 33,554,432 units of posting work.
Each slot pays the [posting list cost](#limits) for each expansion,
including repeats. This covers expanded positions in dictionary lists
for both ordered and Tantivy matching.

The matcher merges each slot's postings by row, sorts and deduplicates
positions, then intersects them with the surviving starts in ordered mode.
Ordered matching keeps the first and current slots. Positive Tantivy slop
keeps all slot unions and uses the [slop work limits](#limits).
Previews compute the segment order once per cached clause and can trace
up to 2,097,152 matching token indices across slots per value.
A single expanded term can still occur in every row.

## Ordered matching

For version 2 and later, `phrase_counts_at` opens one [block list](../storage/postings.md#posting-blocks-from-version-2-onward)
per distinct term of a multiword phrase. Each mapped list gets a full CRC
check. The general matcher advances cursors to the largest current row
until they agree. Each cursor validates blocks, position bounds and streams,
including rows outside the intersection and tails after another list ends.
A missing word stops lookup; the matcher finishes validating earlier lists.
This still requires a sequential pass over all opened lists unless cancelled.

On [rectangular segments](../storage/packed.md#mapped-rectangular-core) the cursor
looks up the field's length column once per frame. It checks every final
position against that column, including on rows excluded by a filter.
Formats with gaps between values still check the separate position extent.

Each block stores the last position of each row with its frequency. If
every term occurs once in a shared row, the exact matcher compares those
positions directly. For a match, word `i` must occur at `start + offset[i]`.

The cursor expands [position dictionaries](../storage/postings.md#position-dictionaries)
into a reusable delta buffer in row order. When the block has exactly
as many position bytes as deltas, each delta must fit in one byte. The
matcher reads those bytes directly and rejects continuation bits, repeated
positions and positions at or beyond the stored last position. Other blocks
use the variable-length decoder.

For shared rows that need decoded positions, the matcher reuses one buffer
of 32-bit positions bounded by the document limit. It keeps one block of
128 frequencies per distinct term and one offset per query word. Repeated
words share decoded positions and advance their offsets independently.

For each start, take the earliest occurrence of each next word that advances
by at least the difference between consecutive query offsets. An earlier end
leaves at least as much room for the remaining words. At word index `i`,
the total extra gap is `end - start - offset[i]`. Once it exceeds the
allowed gap the start cannot match. Later starts can only move each
earliest end forward.

The result contains matching rows in order and their counts. The unused
`last` field is zero. Version 1 uses `phrase_starts`; the `phrase_postings`
wrapper also serves as a reference for differential tests.

### Dense exact pairs

For two distinct words at zero slop, the [matcher](../../tallyho/phrase/phrase.blood)
tries a 64-bit position mask per row when both lists cover at least half
the segment, the field has cached lengths, the distance is below 64 and
the segment has at most 262,144 rows (2 MiB of masks). It stores the first
word's masks by row and counts matching starts with
`popcount(first & (second >> distance))`.

Both lists must use ordinary blocks with gap widths up to eight bits,
single-byte frequencies and deltas, and last positions below 64. If any
block falls outside these limits, the matcher discards partial counts and
restarts the cursor merge. Both paths validate gaps, counts, positions
and field bounds even for rows that cannot match.

With `search_cancellable`, both the mask scan and the ordered cursor
merge check for cancellation at block boundaries. Cancellation stops
the mask scan without restarting the merge. Single-phrase ranking also
checks every 128 matches. A cancelled search returns `.None`.

## Tantivy phrase slop

Set `tantivy_slop` on a `phrase`, `raw_phrase` or
[`regex_phrase`](#tantivy-slop) clause to use Tantivy
0.26.2 phrase frequencies with positive slop. For example, this clause
matches both `red fox` and `fox red`:

```json
{"field":"title","kind":"phrase","text":"red fox","slop":2,"tantivy_slop":true}
```

The default is [ordered matching](#ordered-matching). Slop zero still uses the
exact matcher. Set `ParseOptions.tantivy_slop: true` to opt in for parsed
phrases with positive slop. Phrase prefixes reject this
clause flag. Fuzzy `transpose` controls adjacent characters within a term
independently of phrase slop. Neither [BM25 flag](scoring.md) changes
phrase matching.

JSON `Text` and `ScoredPhrase` accept the same flag and parser option.
For example:

```json
{"field":"meta","kind":"json","slop":2,"tantivy_slop":true,"json":{"ScoredPhrase":{"keys":["a"],"text":"red fox"}}}
```

By default Tallyho merges positions separately in each string and sums
the counts at the path for `ScoredPhrase`. With
[`tantivy_json_positions`](../fields/json-lexical.md#positions-across-strings) enabled,
it merges once across the path. `Text` needs only one match. See the
[comparison limits](../testing/json-conformance.md#positive-slop-and-value-boundaries)
for differences across values and the scope of the reference tests.

### How counts change

The matcher shifts each occurrence by the last query offset minus that
word's offset. Explicit `positions` and gaps from analysis affect this
shift. An exact alignment gives every word the same coordinate.

Each segment processes words in increasing document frequency,
including deleted rows and breaking ties in query order. Ordinary text
uses dictionary frequencies for literal words and distinct matching row counts
for regex slots. JSON uses frequencies at the requested
field and path, independent of `tantivy_stats`. Repeated literal words share
decoded postings and have independent positions in the query. These rules have
visible effects:

- `red fox` matches `red x fox` at slop 1 and `fox red` at slop 2.
- `red red` matches a single `red` at slop 1. Both words can reuse a token.
- For `red fox` at slop 1, a segment containing only `red red fox fox`
  gives frequency 1. Adding a separate `red` document makes `fox` rarer
  and raises the first document's frequency to 2. Merging segments can
  therefore change counts.
- For `a b c` in a segment containing only `b a c b c a`, slops 1, 2 and
  3 give frequencies 1, 0 and 2. Increasing slop can remove a match.

For two words the matcher compares absolute coordinate distance to slop.
When a pair qualifies, it advances the left cursor to the last available
coordinate at or below the right coordinate if possible. It counts one
match and consumes both positions.

For longer phrases each intermediate merge carries positions and costs
forward. It looks ahead on the lower side through the higher coordinate,
then consumes one position on each side. Remaining positions can pair
with the last position on the exhausted side. Only adjacent equal
coordinates coalesce, keeping the lowest cost. The final merge counts
qualifying pairs. BM25 uses that count without a distance penalty.

Ordinary text snippet generation follows the same merges. It records one token path per
candidate, keeping the first path on equal costs, and highlights the paths
of completed matches. Other occurrences of the same words stay unmarked
unless another match selects them.

### Limits

The slop limit is 1,024 for two analyzed words and 255 for three or
more. Tantivy stores intermediate costs in one byte. When lookahead
revisits a lower coordinate, the computed cost can exceed 255 even for
an allowed query. The matcher retains the low byte in that case.

For each ordinary text field and segment, a literal phrase charges each
distinct posting list once before decoding. [Regex phrases](#expansion-limits)
charge each slot separately. The combined budget is 33,554,432 units.
An ordinary list costs its encoded byte length plus nine units per posting.
For a list flagged for [position dictionaries](../storage/postings.md#position-dictionaries),
charge the larger of that cost and `8 * df + total occurrences` across
the entire list, including ordinary blocks.

Each of the two reusable candidate buffers and the optional
snippet path store holds at most 2,097,152 entries. Counting allows
67,108,864 units per phrase, field and segment for position scans and
repeated lookahead. A standalone single-value snippet shares 67,108,864
units across its phrases. Repeated snippets, [passages](../results/passages.md#limits)
and [highlighted pages](../results/passages.md#cost-and-limits) include slop in
their shared 16,777,216 units. This covers preparing the segment order,
scanning positions and tracing paths. Exceeding a limit returns `Limit`.

JSON uses the same candidate buffer limits. Merge work comes from the
[shared JSON budget](../fields/json-lexical.md#query-work) of 10 million units
across strings, clauses and segments.
