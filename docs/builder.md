# Building a segment

`build_segment` visits documents in row order. Each text field has one word
map for the batch. Each word owns a vector of hits: the high 32 bits hold the
row and the low 32 bits hold the position. The 256 MiB segment limit bounds
the row count because every row has a stored record. The 16 MiB document
limit bounds token positions. These integers exist only during the build.

`builder_collect` receives the analyzer for one field. With the default
tokenizer, it numbers the words from `analyze` starting at zero. With an
explicit tokenizer, it preserves positions from `analyze_tokens`, including
gaps and overlapping grams. Field length counts emitted tokens. The extent
is the last emitted position plus one, or zero for an empty field.

The dictionary sorts field names, then words within each field. All hits for
one row and word are adjacent because validation permits each text field only
once per document. The builder groups one word at a time, checks the posting
budget, and passes the rows to `encode_list`. It reuses up to 4,096 position
buffers with at most 64 positions each. A term with many repeats can still
need both its packed hits and its expanded positions during encoding.

The row-based `builder_field` and `builder_dictionary` helpers remain available.
The tests in `tallyho/build_performance_tests.blood` compare their dictionary
entries and posting bytes with the segment writer across the 128-row boundary.
