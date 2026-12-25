# Repeated text fields

Declare `SchemaField { name: "body", kind: .Text, multiple: true }` on a
[typed index](typed-index.md). Supply one `TypedField` per value. The
writer preserves their order, including duplicates, empty strings and
interleaved values from other fields. Schemaless writes still require one
text value per field name.

## Positions and scoring

Each field has its own cursor, initially zero. Analyze each value on its
own, add the cursor to every emitted position and start the next value
one position after the greatest emitted end. A value with no emitted tokens
advances the cursor by one. Filters at the beginning of a value can
leave gaps; filtered words after the last token do not advance the end.
These rules follow [Tantivy's postings writer](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/postings/postings_writer.rs#L134-L159).

With `the` configured as a stopword:

| Values | Position of `a` | Position of `b` | BM25 length |
| --- | ---: | ---: | ---: |
| `["a b"]` | 0 | 1 | 2 |
| `["a", "b"]` | 0 | 2 | 2 |
| `["a", "", "b"]` | 0 | 3 | 2 |
| `["a", "the the", "b"]` | 0 | 3 | 2 |
| `["a the the", "b"]` | 0 | 2 | 2 |
| `["a", "the the b"]` | 0 | 4 | 2 |

[Shingles](filter-tokens.md) stay within a value. At width 2, `["a b", "c d"]`
emits `a b` at 0 and `c d` at 3. The first window ends at 2 (exclusive),
leaving position 2 free. The field has length 2 and extent 5. A value
with no complete window advances the cursor by one.

A contiguous phrase cannot cross this gap. Explicit offsets or slop
can bridge it. A snippet or [passage](passages.md) always shows a single
value; a cross-value phrase alone supplies no local highlight. The result
includes `value_index`, counted from zero among values of that field.

BM25 sums the emitted tokens across the field. Each document contributes
at most once to its document frequency and field statistics. The `raw`
tokenizer counts an empty value once. All values in a field share the
candidate, byte and [filter work budgets](filter-tokens.md#work-limits). Term vectors and postings report
the same field-local positions.

## Storage contract

Repeated `Text` requires at least manifest 7. Indexed repeated text also
requires at least segment 7, including deletion-only segments. Stored-only
repetitions do not raise the segment version. Compounds or shingles require
[flagged formats 8–11](format-v3.md#compatibility).
Earlier readers reject the manifest before appending. The row directory
continues to store one token count and one position extent per distinct
field, in order of first appearance. The extent ends at the last emitted
token and is zero for a field with no tokens.

Segment 7 appends the optional tokenizer, then each row's extents and
its sequence of field ordinals. A zero count selects the implicit sequence
`0, 1, …` for an ordinary row. Otherwise the count is the total number of
text values and each ordinal refers to the row's field list. For example,
`body, title, body` encodes `0, 1, 0`. Readers require first occurrences
in order, one or more occurrences for each listed field, and a repeated
declaration for every reused ordinal. The total number of indexed values
cannot exceed 65,536 per typed document.

Each stored record still holds one string per text value in order, followed
by the application string. `get_typed` preserves all field interleaving
when the index retains source. Without retention it returns text, tags and
numbers in groups. Compaction reads and reindexes the same values. See
[the differential checks](repeated-conformance.md) for the comparison
before and after replacement, deletion and compaction.
