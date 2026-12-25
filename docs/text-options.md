# Text postings and length normalization

Keep the defaults if you need phrase search. For fields used only for
individual words, choose how much information to keep per term and row:

| `SchemaField.index_option` | Posting contents | BM25 term frequency | Multi-token phrases |
| --- | --- | --- | --- |
| `"position"` (default) | Row, frequency and positions | Actual count | Yes |
| `"freq"` | Row and frequency | Actual count | No |
| `"basic"` | Row only | 1 per matching row | No |

`SchemaField.fieldnorms` independently controls the document length used
in [BM25](scoring.md). It defaults to `true`. Set it to `false` to score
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
  [index parsing](index-parse.md) for Boolean pruning and empty analysis.

## Inspection and compatibility

For `body` above, `field_stats` counts five tokens and `term_stats` reports
three occurrences of `red` in two documents. Indexing the same text as
`basic` would keep five tokens and report two occurrences. Both modes return
empty position vectors from `visit_postings`. `term_vector` reanalyzes the
document and can recover repetitions and positions even for `stored: false`.
Snippets still require stored text. See [live inspection](inspect.md).

Keep declarations identical across appends and combined snapshots.
Explicit `"position"` or `true` has the same search behavior as its default
but changes schema identity and selects the [format extension](format-v3.md)
`0x400`. Readers without that extension reject the index. Omit both to
preserve the previous format selection. Rebuild to change declarations;
compaction preserves them.

[Native tests](../tallyho/text_options_tests.blood) cover validation,
inspection, parser recovery, ranking, combined snapshots and explanations.
See [Tantivy comparisons](conformance.md#text-record-options) for the
optional command and differences in phrase-prefix parsing and scoring.
