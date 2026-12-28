# Text postings, field lengths and repeated values

Keep the defaults if you need phrase search. For fields used only for
individual words, choose how much information to keep per term and row:

| `SchemaField.index_option` | Posting contents | BM25 term frequency | Multi-token phrases |
| --- | --- | --- | --- |
| `"position"` (default) | Row, frequency and positions | Actual count | Yes |
| `"freq"` | Row and frequency | Actual count | No |
| `"basic"` | Row only | 1 per matching row | No |

`SchemaField.fieldnorms` independently controls the document length used
in [BM25](../search/scoring.md). It defaults to `true`. Set it to `false` to score
every match with `dl = 1`, even with `tantivy_norms: true`. The average
length still uses actual token totals. A `basic` field with norms enabled
can therefore rank a shorter document above a longer one.

Both settings require an indexed `Text` field in a [typed index](typed-index.md).
In Blood they are `Option<str>` and `Option<bool>`. Omit either for `.None`.
Other spellings, including `Basic` and `positions`, or either setting on an
unindexed field or another kind (including `Json`) give `Error.Invalid`.

## Try it

Pass this batch to `th commit-typed "$idx"` on standard input for a new index:

```json
{
  "schema": {"fields": [
    {"name": "title", "kind": "Text"},
    {"name": "body", "kind": "Text", "index_option": "freq", "fieldnorms": false}
  ]},
  "analyzer": {},
  "documents": [
    {"id": "a", "fields": [
      {"name": "title", "value": {"Text": {"value": "red fox"}}},
      {"name": "body", "value": {"Text": {"value": "red red fox"}}}
    ]},
    {"id": "b", "fields": [
      {"name": "body", "value": {"Text": {"value": "red fox"}}}
    ]}
  ],
  "deletes": []
}
```

Send this query to `th search "$idx"`:

```json
{"clauses":[{"kind":"term","field":"body","text":"red","index_option":"basic"}]}
```

Both documents tie. Remove `index_option` from the clause and `a` wins
because `red` occurs twice. Only `term` and `raw_term` accept this clause
option. `basic` caps scoring frequency at one; `freq`, `position` and
omission use the available frequency. Asking for more detail than the field
stores succeeds. The option leaves membership and index statistics unchanged.

## Which fields can answer a phrase?

The planner checks each field after analysis. A one-token phrase works as
a term and a one-token phrase prefix works as a prefix in all three modes.
With multiple tokens, `phrase`, `phrase_prefix`, `raw_phrase` and
`raw_phrase_prefix` need positions, even with slop or explicit offsets.
`regex_phrase` requires a named positional field and at least two patterns.

- **Direct queries:** Naming an incompatible field returns `Error.Invalid`
  during planning, even for `count`, `explain` or `search` with `limit: 0`.
  An unqualified phrase skips incompatible fields and fails if none can
  run. A direct `term` requires one analyzed token per usable field.
- **Index parser:** `parse_index` can promote a plain operand like `red-fox`
  to a phrase. For `"red fox"` in the example, only `title` can match, so
  only `a` qualifies. The same applies with `default_fields: ["body", "title"]`.
  Both parsers silently skip unavailable alternatives when one can run.
- **No usable alternative because positions are missing:** For
  `body:"red fox"` or the same unqualified phrase with only `body` as
  a default, strict parsing returns `Error.Invalid`. `parse_index_lenient`
  removes the operand and warns `positions unavailable for body` at its
  starting UTF-8 byte offset. Each unavailable field gets a warning.
  If that was the only operand, the query matches nothing. See
  [index parsing](../search/index-parse.md) for Boolean pruning and empty analysis.

## Inspection and compatibility

For `body` above, `field_stats` counts five tokens and `term_stats` reports
three occurrences of `red` in two documents. Indexing the same text as
`basic` would keep five tokens and report two occurrences. Both modes return
empty position vectors from `visit_postings`. `term_vector` reanalyzes the
document and can recover repetitions and positions even for `stored: false`.
Snippets still require stored text. See [live inspection](../results/inspect.md).

Keep declarations identical across appends and combined snapshots.
Explicit `"position"` or `true` has the same search behavior as its default
but changes schema identity and selects the [format extension](../storage/format.md)
`0x400`. Readers without that extension reject the index. Omit both to
preserve the previous format selection. Rebuild to change declarations;
compaction preserves them.

[Native tests](../../tallyho/fields/text_options_tests.blood) cover validation,
inspection, parser recovery, ranking, combined snapshots and explanations.
See [Tantivy comparisons](../testing/conformance.md#text-record-options) for the
optional command and differences in phrase-prefix parsing and scoring.

## Repeated text fields

Declare `SchemaField { name: "body", kind: .Text, multiple: true }` on a
[typed index](typed-index.md). Supply one `TypedField` per value. The
writer preserves their order, including duplicates, empty strings and
interleaved values from other fields. Schemaless writes still require one
text value per field name.

### Positions and scoring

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

[Shingles](../analysis/filter-tokens.md) stay within a value. At width 2, `["a b", "c d"]`
emits `a b` at 0 and `c d` at 3. The first window ends at 2 (exclusive),
leaving position 2 free. The field has length 2 and extent 5. A value
with no complete window advances the cursor by one.

A contiguous phrase cannot cross this gap. Explicit offsets or slop
can bridge it. A snippet or [passage](../results/passages.md) always shows a single
value; a cross-value phrase alone supplies no local highlight. The result
includes `value_index`, counted from zero among values of that field.

BM25 sums the emitted tokens across the field. Each document contributes
at most once to its document frequency and field statistics. The `raw`
tokenizer counts an empty value once. All values in a field share the
candidate, byte and [filter work budgets](../analysis/filter-tokens.md#work-limits). Term vectors and postings report
the same field-local positions.

### Storage contract

Repeated `Text` requires at least manifest 7. Indexed repeated text also
requires at least segment 7, including deletion-only segments. Stored-only
repetitions do not raise the segment version. Compounds or shingles require
[flagged formats 8–11](../storage/format.md#compatibility).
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
[the differential checks](../testing/conformance.md#compare-repeated-text-fields-with-tantivy) for the comparison
before and after replacement, deletion and compaction.
