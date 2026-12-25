# Inspect the term dictionary

Use the same `Index` for all pages. These functions borrow the snapshot and
skip deleted and superseded rows by default. They read metadata and posting lists without
loading stored documents. All result types and `TermQuery` support `std.Json`.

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
- [`terms_with_prefix(index, query, filter)`](inspection-compatibility.md)
  ranks the eligible terms by document count, then by ascending term.
  Pass `.None` for the whole dictionary or `.Some(query)` for live matches.
  The search query's pagination has no effect on membership.
- `visit_postings(index, field, term, visit)` calls `visit` with a borrowed
  `LivePosting { id, frequency, positions }` for each live document in segment
  and row order. The ID is the stable document string. Positions are zero-based
  token offsets in the field (`Vec<u32>`). With [reduced postings](text-options.md),
  positions are empty and frequency is the count (`freq`) or one (`basic`). Return `false` to stop. The returned
  `u64` counts callbacks, including the one that stopped the visit. Earlier
  callbacks can have run when a later list fails validation.

Set `TermQuery.physical` to `true` for `terms` or unfiltered `terms_with_prefix`
to include deleted and superseded rows in both counts. This can reveal terms
that occur only in obsolete documents. The results contain terms and counts
only. A filter always restricts counting to live matches. Exact statistics
and posting visits remain live.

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
page. Only `terms` uses this key for pagination. `terms_with_prefix` applies
the lexical bound before ranking the entire remaining range.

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
