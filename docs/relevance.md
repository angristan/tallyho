# Explaining relevance

Use the same `Index` snapshot for search and explanation:

```blood
let page = search(index, query)?
for hit in page.hits {
    let details = explain(index, query, hit.id)?
    assert details.matched && details.score == hit.score
}
```

`explain` returns a JSON-serializable `Explanation`. A missing or deleted ID
raises `Error.Missing`. For a live document, `matched` describes membership
before pagination, even for a count-only query. Numeric sorting and tie breaks
affect rank independently of `score`.

- `generation` and `id` identify the snapshot and document.
- `passed_filters` reports whether the ID, tag and range filters accept the row.
- `clauses` follows query order. Each entry contains the original `clause`,
  planned `words`, its independent `matched` flag and its boosted `score`
  across matching fields. A matching prohibition scores zero and excludes
  the document. Zero-boost matches still count toward Boolean requirements.
- `nodes` follows query order, with the root last. Each entry includes the
  original `node`, its Boolean result and its score after the node boost.
  A failed branch or a `not` node scores zero. A clause can appear in
  several leaves, so use the root score for a tree.
- `base` is the accepted row's score before decay. `decay_factor` is the
  multiplier applied by search, or 1 when the timestamp is absent.
  `score = base * decay_factor`. Rejected rows have zero `base` and `score`;
  their individual clause and node results remain visible.

`explain` plans with offset 0 and limit 1, then looks up the live ID.
It collects snapshot statistics but evaluates scores only for that row.
Each clause runs independently of filters and earlier prohibitions. On
block lists, single-term scans seek to the target block after the mapped
list CRC check. Phrase matching and statistics can still read other rows.
Check access before exposing details about a filtered document.

## Zero and overflowing scores

A `not` node, a zero boost or a `constant` parent suppresses descendant
scores while preserving their matches. A constant match contributes its own
boost. A shared clause can still score through another leaf. Suppressed
scores are zero with `overflowed: false`.

A nonfinite clause or node contribution appears as `score: 0.0` with
`overflowed: true` so the explanation can be encoded as JSON. For example,
a leaf can overflow inside an `and` that fails. The failed parent scores
zero and a sibling can still win. A nonfinite final score for an accepted
row raises `Error.Invalid` in ranked search or when explaining that row.
Explaining another ID can succeed even if search fails. Counting skips
scores entirely.

Use `base` for the combined score. Flat queries add each field in search
order, so summing the displayed clause subtotals can round differently.

## Finding similar documents

```blood
let related = more_like_this(index, "seed", Similarity {
    fields: ["title", "body"], max_terms: 8
})?
let page = search(index, related)?
```

By default, `more_like_this` reads a live seed by ID and excludes that ID from the
results. To find matches for text outside the index, pass values in the
same format as `Document.text`:

```blood
let text: Vec<Field> = [Field { name: "title", value: "Oak forest" }]
let related = more_like_this_text(index, text, Similarity { min_df: 1 })?
let page = search(index, related)?
```

An external seed contributes nothing to document frequencies. Use `min_df: 1`
to include terms found in just one live document. Repeated values of a field
share term counts. Values in different fields count separately. A field or
term with no live postings contributes no clauses.

Both functions return a regular `Query` with one `should` clause per selected
field and term. Keep the sorted `allowed_ids` list when adjusting pagination
or adding filters. An empty seed or a seed with no qualifying terms produces
an empty list, so search returns zero hits. Regenerate the query when you
change snapshots.

`Similarity` accepts these JSON fields:

| Field | Default | Meaning |
| --- | --- | --- |
| `tantivy_mlt` | `false` | Use the Tantivy scoring and eligibility rules below |
| `fields` | `[]` | All text fields, or up to 64 field names |
| `max_terms` | 12 | Keep 1–256 clauses across all fields |
| `min_tf` | 1 | Minimum occurrences in the seed field |
| `min_df` | 2 | Minimum live documents with the term in that field, including an indexed seed |
| `max_df` | Maximum `u64` | Inclusive upper bound on the same count |
| `min_word_len` | 0 | Minimum Unicode scalar count in the analyzed term |
| `max_word_len` | Maximum `u64` | Inclusive upper bound on the same length |
| `exclude_terms` | `[]` | Exact indexed spellings to skip across all fields |
| `boost` | 1.0 | Finite, nonnegative multiplier on each selected clause's weight |

The analyzer groups spellings before counting. For example, if it maps
`Rabbits` to `rabbit`, use `exclude_terms: ["rabbit"]`. Each `raw_term`
clause keeps the indexed spelling, bypassing a second analysis.
By default, terms rank by `(1 + ln(tf)) * idf`, using the same live field IDF as BM25.
Ties sort by field name, then indexed spelling. Search applies ordinary BM25
with the selected weight multiplied by `boost`. Zero preserves matches and
gives them zero scores.

Zero `min_tf`, `min_df` or `max_terms`, reversed bounds, invalid field names,
empty exclusions and invalid boosts raise `Error.Invalid`. A missing seed ID
raises `Error.Missing`. `Error.Limit` covers the option caps above and:

- 262,144 external values and 64 distinct selected external fields.
- 256 KiB of selected field names and values combined, 1,024 bytes per field
  name and 65,536 bytes per analyzed term passing `min_tf`.
- 4,096 excluded terms totaling at most 256 KiB, each at most 65,536 bytes.
- 4,096 distinct analyzed field/term pairs before filtering.
- 65,536 candidate IDs totaling at most 4 MiB before JSON escaping.

These limits bound the seed and generated query. Computing live frequencies
and gathering IDs still requires reading postings from the index.

### Comparing similar documents with Tantivy

Pass `{"tantivy_mlt":true,"min_tf":1,"min_df":1}` to `similar` or as the
`options` object for `similar-text`. Set thresholds explicitly when comparing
engines. This switch keeps Tallyho's option defaults and changes both APIs:

- An indexed seed can match itself. Word lengths count UTF-8 bytes, so
  `café` passes a minimum of five.
- Selection uses `tf * idf`. The population is the number of live documents
  across all fields. The frequency counts physical rows in segments with
  at least one live document, including deleted rows. The `min_df` and
  `max_df` thresholds use this frequency.
- Divide each selected weight by the largest across all fields, then multiply
  by `boost`. Each matching term scores once per target field, with BM25
  length normalization using `tantivy_norms`. At scoring time both the
  population and the frequency use [physical rows](scoring.md). Only live
  documents can match.

If a term's physical frequency exceeds the number of live documents,
Tantivy 0.26.2 can panic while selecting terms. Tallyho caps the frequency
at the live count for that IDF calculation. It preserves the original
frequency for the thresholds and for scoring.

Run the [optional comparison](../tests/similarity_conformance.py) with the
[conformance environment](conformance.md):

```sh
python3 -ISB tests/similarity_conformance.py ./th --binding "$TANTIVY_PATH"
```

It compares IDs, totals and scores for 40 queries at each of three stages:
initial indexing, replacement with deletions and compaction. The reference
rebuilds from live documents for the last stage. Both seed APIs matched
on all 120 pages with a maximum absolute score difference below 0.000001.

The [native tests](../tallyho/similarity_compat_tests.blood) compare scores
with Python Tantivy 0.26.2 on small text indexes, including sparse fields.
Scores can differ through rounding and analyzer choices. Tallyho keeps its
deterministic tie order and strict `max_terms` cap. With `max_query_terms=1`,
the binding sometimes retained two terms, even with unequal weights.
