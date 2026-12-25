# Inspect the live term dictionary

Use the same `Index` for all pages. These functions borrow the snapshot and
skip deleted and superseded rows. They read metadata and posting lists without
loading stored documents. All result types and `TermQuery` support `std.Json`.

Pass a single text field name. Terms, prefixes and continuation keys use the
**already analyzed spelling** in the dictionary. For example, if the analyzer
indexed `Fox` as `fox`, pass `fox`. Inspection applies no case conversion,
stemming, synonym expansion or tokenization.

- `field_stats(index, field)` returns `FieldStatistics { field, documents, tokens }`.
  `documents` includes live documents with an empty value for this field.
  `tokens` counts analyzed tokens, including repetitions.
- `term_stats(index, field, term)` returns `TermStatistics { term, documents, occurrences }`.
  A document containing `fox fox` contributes one document and two occurrences.
  Missing fields and terms have zero counts.
- `terms(index, query)` returns a `Vec<TermStatistics>` in ascending UTF-8 byte
  order. Each live term appears once, with counts summed across segments.
- `visit_postings(index, field, term, visit)` calls `visit` with a borrowed
  `LivePosting { id, frequency, positions }` for each live document in segment
  and row order. The ID is the stable document string. Positions are zero-based
  token offsets in the field (`Vec<u32>`). Return `false` to stop. The returned
  `u64` counts callbacks, including the one that stopped the visit. Earlier
  callbacks can have run when a later list fails validation.

## Page through a prefix

```blood
let query = tallyho.TermQuery { field: "title", prefix: "ca", limit: 50 }
let page = tallyho.terms(index, query)?
if page.len() == query.limit {
    query.after = page[page.len() - 1].term.clone()
    let next = tallyho.terms(index, query)?
}
```

The empty prefix selects the whole field. `after` defaults to the empty string.
A nonempty key must start with the prefix and excludes all terms up to and
including the key. A short page ends the scan. The default limit is 100;
zero returns an empty page.

## Limits and errors

Invalid field names, empty exact terms and incompatible continuation keys
fail with `Error.Invalid`. Exceeding any of these per-call limits fails with
`Error.Limit`:

- 65,536 bytes per field name and 16 MiB per term, prefix or continuation key.
- 65,536 segments for term inspection, 1,000,000 segment lists and 256 MiB of
  encoded lists, including deleted postings.
- 10,000 results per dictionary page and 16 MiB of cumulative dictionary keys
  queued during the merge, including duplicates and lookahead.
- 256 MiB of cumulative live IDs copied during a posting visit.

Field totals come from the snapshot cache. Enumeration seeks into each sorted
dictionary and keeps one pending term per segment. Current formats stream
postings with the phrase decoder, retaining positions for one row at a time.
Version 1 decodes a complete matching list within the existing codec limits.
Early stop skips later lists. Checksums cover the whole selected list on
mapped formats that store them. Malformed data encountered during decoding
fails with `Error.Corrupt`. Use `verify(index)` to check the entire snapshot.
