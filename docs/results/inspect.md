# Inspect the term dictionary

Use the same `Index` for all pages. The dictionary and posting APIs borrow the snapshot and
skip deleted and superseded rows by default. They read metadata and posting
lists without loading stored documents. All result types and `TermQuery`
support `std.Json`. To analyze the stored text of one document, use a
[term vector](#document-term-vectors-and-similarity).

Pass a single text field name. Terms, prefixes and continuation keys use the
**already analyzed spelling** in the dictionary. For example, if the analyzer
indexed `Fox` as `fox`, pass `fox`. Inspection applies no case conversion,
stemming, synonym expansion or tokenization.

- `field_stats(index, field)` returns `FieldStatistics { field, documents, tokens }`.
  `documents` includes live documents with an empty value for this field.
  `tokens` counts analyzed tokens, including repetitions.
- `term_stats(index, field, term)` returns `TermStatistics { term, documents, occurrences }`.
  A document containing `fox fox` contributes one document and two occurrences
  with `position` or `freq`, and one occurrence with `basic`.
  An absent term has zero counts. Schemaless snapshots also return zero
  for absent fields. Formats 9–11 require a declared indexed text field.
- `terms(index, query)` returns a `Vec<TermStatistics>` in ascending UTF-8 byte
  order. Each eligible term appears once, with counts summed across segments.
- [`terms_with_prefix(index, query, filter)`](#rank-terms-by-document-count)
  returns the most frequent terms in the range.
- `visit_postings(index, field, term, visit)` calls `visit` with a borrowed
  `LivePosting { id, frequency, positions }` for each live document in segment
  and row order. The ID is the stable document string. Positions are zero-based
  token offsets in the field (`Vec<u32>`). With [reduced postings](../fields/text-options.md),
  positions are empty and frequency is the count (`freq`) or one (`basic`). Return `false` to stop. The returned
  `u64` counts callbacks, including the one that stopped the visit. Earlier
  callbacks can have run when a later list fails validation.

Set `TermQuery.physical` to `true` for `terms` or unfiltered `terms_with_prefix`
to include deleted and superseded rows in both counts. This can reveal terms
that occur only in obsolete documents. The results contain terms and counts
only. Exact statistics and posting visits remain live.

## Page through a prefix

```blood
let query = tallyho.TermQuery { field: "title", prefix: "ca", limit: 50 }
let page = tallyho.terms(index, query)?
if page.len() == query.limit {
    query.after = .Some(page[page.len() - 1].term.clone())
    let next = tallyho.terms(index, query)?
}
```

The empty prefix selects the whole field. Omit `after` for the first page.
A supplied key must start with the prefix and excludes all terms up to and
including the key. With an empty prefix, `.Some("")` skips a raw empty term.
A short page ends the scan. The default limit is 100; zero returns an empty
page. Only `terms` uses this key for pagination.

## Rank terms by document count

Use `terms_with_prefix(index, TermQuery { field: "title", prefix: "ca", limit: 2 }, .None)`
for the two terms starting with `ca` that appear in the most documents.
Ties sort by ascending term, regardless of occurrences. Pass `.None` for
the whole dictionary or `.Some(query)` to count only matching documents.
An explicit filter, including `.Some(Query {})`, always counts live matches,
even with `physical: true`. The filter's sort, offset and limit have no
effect on membership.

`after` restricts the lexical range **before** ranking. It cannot resume a
ranked page. Ranking scans the entire eligible range even for a small limit.
It retains at most `limit` winners and shares the inspection budgets across
segments. Ranked and physical scans use the search frequency decoder and
skip position deltas.

## Limits and errors

Invalid field names and incompatible continuation keys fail with
`Error.Invalid`. Only a raw analyzer configured to emit empty strings
accepts an empty exact term. Exceeding any of these per-call limits fails with
`Error.Limit`:

- 65,536 bytes per field name and 16 MiB per term, prefix or continuation key.
- 65,536 segments for term inspection, 1,000,000 segment lists and 256 MiB of
  encoded lists, including deleted postings.
- 10,000 results per dictionary page and 16 MiB of cumulative dictionary keys
  queued during the merge, including duplicates and lookahead.
- 16,777,216 physical rows when evaluating a ranked prefix filter.
- 256 MiB of cumulative live IDs copied during a posting visit.

Field totals come from the snapshot cache. Enumeration seeks into each sorted
dictionary and keeps one pending term per segment. Current formats stream
positional postings one row at a time and scan counts for reduced lists.
Version 1 decodes a complete matching list within the existing codec limits.
Early stop skips later lists. Checksums cover the whole selected list on
mapped formats that store them. Malformed data encountered during decoding
fails with `Error.Corrupt`. Use `verify(index)` to check the entire snapshot.

## Document term vectors and similarity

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

### Compare two documents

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

### Selection and limits

Both requests and results support JSON. Omit `fields` or pass `[]` for all
text fields. Duplicate names count once. Absent fields contribute no terms.
Invalid names return `Invalid`; deleted or unknown IDs return `Missing`.

Each request accepts up to 64 field names of at most 1,024 bytes each.
Each document allows 262,144 bytes of selected text including field names,
1,024 bytes per selected name and 4,096 distinct field and term pairs.
Exceeding a bound returns `Limit` without truncation. The reader still
decodes the full stored record before applying the field selection.

## Compatibility with tantivy-py 0.26.2

Python's omitted limit returns all terms. Tallyho defaults to 100 and
caps the limit at 10,000. Zero returns no terms.

Set `physical: true` in either dictionary request to reproduce the binding's
unfiltered counts for the same retained postings. Each indexed version of a
document contributes once per term, including superseded and deleted versions.
`occurrences` sums recorded frequencies across those versions. Basic postings
record one occurrence per document. Compaction drops obsolete postings, so
physical counts can differ between indexes with the same live documents.

In the comparison below, after replacing one document and deleting another,
the physical dictionary reports four documents and five occurrences for
`cat`. The live dictionary reports two documents and two occurrences and
omits the deleted term `cab`.

### Read numeric fast fields by ID

`fast_field_values(index, "price", ids)` resolves live IDs in input order,
including duplicates, and reads the first numeric value without loading stored
documents. Missing values yield `.None`; unknown or deleted IDs fail the
batch with `.Missing`. Use `fast_values` for all values of one document.

Python uses snapshot addresses and supports fast i64, u64, f64 and bool.
Native typed schemas also support dates. Untyped columns return i64 and
an absent column yields missing values. Batches allow 100,000 IDs and
16 MiB of lookup keys (ID plus field name for every ID).

### Reproduce the comparison

Use a release build and the trusted `site-packages` directory from the
[benchmark environment](../benchmarks/methods/search.md):

```sh
python3 -ISB tests/inspection_conformance.py ./th --binding "$TANTIVY_PATH"
```

The [driver](../../tests/inspection_conformance.py) compares ranked terms
and document counts directly with the binding. It sorts the binding's full
unfiltered results by term for lexical pages. The binding returns document
frequencies only, so the driver counts occurrences separately from the
synthetic input. It exercises lexical ties,
accented and case-sensitive prefixes, term filters, empty results and
limits that cut through ties. It resolves live Tantivy addresses again
after each commit, including a replacement and a deletion. A fresh index
of surviving rows supplies the reference for Tallyho's compaction.
The numeric cases cover all four shared types, first values, missing
columns, empty batches, repeated IDs and changed order.
