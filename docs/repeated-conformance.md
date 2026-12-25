# Compare repeated Text fields with Tantivy

Run the optional [driver](../tests/repeated_conformance.py) with a release
build of `th` and the trusted [Tantivy 0.26.2 binding](benchmark.md):

```sh
python3 -ISB tests/repeated_conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the worker imports Tantivy. It builds in-memory indexes from synthetic
documents. The parent runs `th` against temporary typed indexes. Each index
retains source and declares `body` and `title` as `Text` with `multiple: true`.
Each value gets its own field entry, including duplicates.

## Contract

Check stored order, live IDs, term and phrase membership, and BM25 scores
after the initial commit, after replacements and a deletion, and after
compaction. Compare the compacted index with a fresh Tantivy index of live
rows so obsolete rows no longer affect scoring. Use `tantivy_stats` and
`tantivy_norms`, plus `tantivy_slop` for positive slop. Compare scores by ID
with relative tolerance 2e-5 and absolute tolerance 1e-6.

Run default simple analysis, simple analysis with stopword `the`, and raw
analysis of nonempty values. Each field has its own cursor. With the stopword
filter, `["a","b"]` puts the terms two positions apart, `["a","","b"]` and
`["a","the the","b"]` put them three apart, and `["a","the the b"]` puts
them four apart. All four have length two.

The binding exposes relative distances through phrase queries. The driver
checks fixed and fixture-derived offsets with `raw_phrase`. It also checks
Tallyho term vectors and postings against a small position model for these
ASCII fixtures, following Tantivy's [indexing cursor](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/postings/postings_writer.rs#L134-L159).
