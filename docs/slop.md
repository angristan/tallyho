# Tantivy phrase slop

Set `tantivy_slop` on a `phrase` or `raw_phrase` clause to use Tantivy
0.26.2 phrase frequencies with positive slop. For example, this clause
matches both `red fox` and `fox red`:

```json
{"field":"title","kind":"phrase","text":"red fox","slop":2,"tantivy_slop":true}
```

The default is [ordered matching](phrases.md). Slop zero still uses the
exact matcher. Set `ParseOptions.tantivy_slop: true` to opt in for parsed
phrases with positive slop. Phrase prefixes and regex phrases reject this
clause flag. Fuzzy `transpose` controls adjacent characters within a term
independently of phrase slop. Neither [BM25 flag](scoring.md) changes
phrase matching.

## How counts change

The matcher shifts each occurrence by the last query offset minus that
word's offset. Explicit `positions` and gaps from analysis affect this
shift. An exact alignment gives every word the same coordinate.

Each segment processes words in increasing dictionary document frequency,
including deleted rows and breaking ties in query order. Repeated words share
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

Snippet generation follows the same merges. It records one token path per
candidate, keeping the first path on equal costs, and highlights the paths
of completed matches. Other occurrences of the same words stay unmarked
unless another match selects them.

## Limits

Two-word queries accept slop up to 1024. Three or more words accept up
to 255. Tantivy stores intermediate costs in one byte. When lookahead
revisits a lower coordinate, the computed cost can exceed 255 even for
an allowed query. The matcher retains the low byte in that case.

For each field and segment, a phrase decodes each distinct posting list once.
The combined budget is 33,554,432 units, charged as encoded bytes plus nine
units per posting. Each of the two reusable candidate buffers and the optional
snippet path store holds at most 2,097,152 entries. Each count or highlight
operation allows 67,108,864 units for position scans, repeated lookahead and
path traversal. Exceeding a limit returns `Limit`.
