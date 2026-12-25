# Document term vectors and similarity

Use `term_vector(index, request)` to see how Tallyho analyzes one live document.
`VectorRequest` takes a stable document ID and an optional list of text fields:

```json
{"id":"a","fields":["title"]}
```

For the title `Fox, owl fox` with the simple analyzer, the `TermVector` result is:

```json
{
  "generation": 1,
  "id": "a",
  "tokens": 3,
  "terms": [
    {"field":"title","term":"fox","frequency":2,"positions":[0,2]},
    {"field":"title","term":"owl","frequency":1,"positions":[1]}
  ]
}
```

Terms sort by field, then normalized spelling. Positions count tokens from zero
in each field. The reader decodes the stored document, runs the snapshot's
analyzer on selected text and checks each token count against the row metadata.
This reconstructs the vector without reading postings. Use `verify` to check
the index files.

## Compare two documents

`document_similarity(index, request)` accepts a `SimilarityRequest`:

```json
{"left":"a","right":"b","fields":["title","body"]}
```

`DocumentSimilarity` returns `generation`, `score` (0 to 1) and `shared_terms`,
the number of distinct field and term pairs present in both documents.
The same word in different fields contributes no overlap. Empty or disjoint
vectors score zero.

The score is the cosine of two sparse vectors. Each coordinate uses the
`more_like_this` weight `(1 + ln(tf)) * ln((N + 1) / (df + 0.5))`. Here `tf`
counts occurrences in that field, `N` counts live documents with the field,
and `df` counts those containing the term. The comparison uses all selected
terms. It reads live frequency statistics from the snapshot, which can require
scanning posting lists in segments with deleted or replaced rows.

## Selection and limits

Both requests and results support JSON. Omit `fields` or pass `[]` for all
text fields. Duplicate names count once. Absent fields contribute no terms.
Invalid names return `Invalid`; deleted or unknown IDs return `Missing`.

Each request accepts up to 64 field names of at most 1,024 bytes each.
Each document allows 262,144 bytes of selected text including field names,
1,024 bytes per selected name and 4,096 distinct field and term pairs.
Exceeding a bound returns `Limit` without truncation. The reader still
decodes the full stored record before applying the field selection.
