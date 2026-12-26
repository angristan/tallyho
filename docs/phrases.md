# Ordered phrase counts

Each match contributes one count per starting position in a field. For
example, `red red red` contains two exact matches of `red red`. In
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
positive ordered slop. See [Tantivy slop](slop.md) for the optional
alternative.

For [indexed JSON strings](json-lexical.md), set the offsets on the
enclosing clause for either `Text` or `ScoredPhrase`. For example:

```json
{"field":"meta","kind":"json","positions":[0,2],"json":{"Text":{"keys":["a"],"text":"red fox"}}}
```

With ordinary word tokenization this matches `{"a":"red x fox"}`.
By default each string starts its own sequence, so `{"a":["red","fox"]}` misses
even with slop. Set [`tantivy_json_positions`](json-lexical.md#positions-across-strings)
to true for the example to match both rows. JSON checks positions in
the projected strings. The block lists below apply to ordinary text fields.

## Ordered matching

For version 2 and later, `phrase_counts_at` opens one [block list](blocks.md)
per distinct term of a multiword phrase. Each mapped list gets a full CRC
check. The general matcher advances cursors to the largest current row
until they agree. Each cursor validates blocks, position bounds and streams,
including rows outside the intersection and tails after another list ends.
A missing word stops lookup; the matcher finishes validating earlier lists.
This still requires a sequential pass over all opened lists unless cancelled.

On [rectangular segments](packed.md#mapped-rectangular-core) the cursor
looks up the field's length column once per frame. It checks every final
position against that column, including on rows excluded by a filter.
Formats with gaps between values still check the separate position extent.

Each block stores the last position of each row with its frequency. If
every term occurs once in a shared row, the exact matcher compares those
positions directly. For a match, word `i` must occur at `start + offset[i]`.

The cursor expands [position dictionaries](blocks.md#position-dictionaries)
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

For two distinct words at zero slop, the [matcher](../tallyho/phrase.blood)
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

## Prefixes and regexes

A one-word phrase prefix becomes a prefix. For longer inputs the matcher
finds starts of the complete words, then tests the final prefix within the
remaining slop. It allows up to 1,024 suffix terms per field and segment.
`"red fo"*` scores once per matching field at the clause boost.
`"quick red fo"*` scores all starts of `quick red` with BM25 in a qualifying
field, including starts followed by a different suffix.

`regex_phrase` requires a field and 2–64 whole-term patterns in `terms`.
Each slot combines matching posting lists and deduplicates positions.
The matcher allows 1,024 expansions across slots per segment, counting
repeated patterns separately. By default a match earns the clause boost
once. See [regex phrase scoring](scoring.md#other-contributions) for BM25.
