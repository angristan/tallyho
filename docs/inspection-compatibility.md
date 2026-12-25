# Inspection compatibility with tantivy-py 0.26.2

`terms(index, query)` pages through live terms in lexical order by default.
Use `terms_with_prefix(index, TermQuery { field: "title", prefix: "ca", limit: 2 }, .None)`
for the most frequent terms. Pass `.Some(query)` to count only matching documents.
The filter's sort, offset and limit do not select a page of hits.

Set `physical: true` in either dictionary request to reproduce the binding's
unfiltered counts for the same retained postings. Each indexed version of a
document contributes once per term, including superseded and deleted versions.
`occurrences` sums recorded frequencies across those versions. Basic postings
record one occurrence per document. Compaction drops obsolete postings, so
physical counts can differ between indexes with the same live documents.

An explicit filter, including `.Some(Query {})`, always counts live matches.
In the comparison below, after replacing one document and deleting another,
the physical dictionary reports four documents and five occurrences for
`cat`. The live dictionary reports two documents and two occurrences and
omits the deleted term `cab`.

Ties sort by ascending term, regardless of occurrences. Ranked and physical
scans use the search frequency decoder and skip position deltas; use `verify`
for full index validation.

- `after` restricts the lexical range **before** ranking. It cannot resume a
  ranked page. The native limit defaults to 100 and caps at 10,000; Python's
  omitted limit returns all terms. Zero returns no terms.
- Ranking scans the entire eligible range even for a small limit. It retains
  at most `limit` winners and shares the existing inspection budgets across
  segments. Filtering additionally permits 16,777,216 physical rows.

`fast_field_values(index, "price", ids)` resolves live IDs in input order,
including duplicates, and reads the first numeric value without loading stored
documents. Missing values yield `.None`; unknown or deleted IDs fail the
batch with `.Missing`. Use `fast_values` for all values of one document.

Python uses snapshot addresses and supports fast i64, u64, f64 and bool.
Native typed schemas also support dates. Untyped columns return i64 and
an absent column yields missing values. Batches allow 100,000 IDs and
16 MiB of lookup keys (ID plus field name for every ID).

## Reproduce the comparison

Use a release build and the trusted `site-packages` directory from the
[benchmark environment](benchmark.md):

```sh
python3 -ISB tests/inspection_conformance.py ./th --binding "$TANTIVY_PATH"
```

The [driver](../tests/inspection_conformance.py) compares ranked terms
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
