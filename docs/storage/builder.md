# Building a segment

The builder validates IDs and field multiplicity
before building postings. The [typed projection](../../tallyho/fields/schema.blood) puts
indexed text in `text`, whole fast strings and literal keys in `tags`, and
sortable keys in `numbers`. Indexed and fast text share the string in
the row's tags. For the 16 MiB document limit, [`projected_size`](../../tallyho/index/builder.blood)
measures the JSON encoding with those duplicate text entries and their
commas removed. It includes escaping, empty arrays and the stored payload.
Each repeated occurrence still counts. [JSON path projections](../fields/json-fields.md#limits)
have additional checks before the builder writes the directory.

The builder visits documents in row order. Each indexed text field has one
word map per segment. Each word owns a vector of 64-bit hits. The high 32
bits hold the row. With `position`, the low 32 bits hold a position. With
`freq` or `basic`, they hold a count: [collection](../../tallyho/postings/reduced.blood)
increments the last hit when the same word occurs again in the same row.
The 256 MiB segment limit bounds the row count because every row has a
stored record. The document and analysis limits bound positions and
counts. These packed integers exist only during the build.

The builder compiles the default and [field analyzers](../analysis/field-analysis.md)
once per batch. It preserves gaps and overlapping grams. For [repeated
text](../fields/text-options.md#repeated-text-fields), each field has a cursor and a shared analysis
budget. Each value starts one position beyond the previous end. A value
that emits nothing advances the cursor by one. Field length sums emitted
tokens. Extent is the last emitted position plus its position length, or
zero if none survive. A row with repeats also records field ordinals in
input order.

For simple analysis without synonyms or a custom tokenizer, the
[default collector](../../tallyho/analysis/lexicon.blood) can write positions straight
to the word map. It borrows words already in lowercase and reuses a
buffer when a word needs case conversion. The [collection tests](../../tallyho/analysis/token_collection_tests.blood)
compare the positions with ordinary analysis across rows and Unicode
boundaries.

The dictionary sorts field names, then words within each field. All hits for
one row and word are adjacent because the builder finishes every value in
a row before starting the next. Both encoders write directly from the packed
hits and reuse a byte buffer across terms. The expanded posting budget charges
eight units per matching row and one per original occurrence in every mode,
including `basic`. One unit is eight bytes; a list has 33,554,432 units.

- The [position encoder](../../tallyho/postings/position_encoder.blood) checks strict
  hit order and counts distinct rows. For each block it keeps 129 offsets
  delimiting up to 128 rows, packs row gaps, writes counts and last positions,
  then writes the remaining position deltas.
- The [reduced encoder](../../tallyho/postings/reduced.blood) gets the document frequency
  from the vector length. It writes row gaps for both modes and one count
  per matching row for `freq`. `basic` gives each matching row an implicit
  frequency of one. Field lengths still include every token.

The builder keeps field lengths in row order while it encodes the
dictionary. Once the position lists are gone, it copies the IDs, tags
and numbers into row metadata. A disk writer only builds the tag
dictionaries needed for [packed columns](packed.md). An in-memory
segment, including one used to evaluate a pending delete, keeps the full
query columns and live-row information.

The row-based `builder_field` and `builder_dictionary` helpers remain available.
[Builder tests](../../tallyho/postings/build_performance_tests.blood) compare their dictionary
entries and posting bytes with the segment writer across the 128-row boundary.
The [position](../../tallyho/postings/position_encoder_tests.blood) and
[reduced](../../tallyho/postings/reduced_tests.blood) tests also compare bytes directly
with the reference codecs. See the [commit and memory measurements](../benchmarks/methods/text.md#direct-encoding-results).
