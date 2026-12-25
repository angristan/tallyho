# Native Tantivy comparisons

The optional Rust project runs the `tests/tantivy.py` workload directly
against Tantivy and tests phrase slop on JSON paths. From the repository
root, with trusted dependencies available locally:

```sh
cargo build --frozen --release --manifest-path tests/native-tantivy/Cargo.toml
export PATH="$PWD/tests/native-tantivy/target/release:$PATH"
json-slop | python3 -ISB tests/native_json_slop.py ./th
```

`json-slop` constructs queries with Tantivy's Rust API. The check compares
45 cases against both Tallyho JSON phrase predicates, including positive
slop, explicit positions, repeated terms and boundaries between values.

## Benchmark commands

Each command prints one JSON object. Use a fresh directory for each index.

```sh
printf '%s\n' \
  '{"documents":[{"id":"d00000000","text":[{"name":"body","value":"database migration"}]}]}' \
  '{"documents":[{"id":"d00000001","text":[{"name":"body","value":"quasar"}]}]}' \
  | native-tantivy build ./tv
printf '%s\n' '{"repeats":101,"queries":[{"limit":20,"clauses":[{"field":"body","kind":"term","text":"quasar"}]}]}' \
  | native-tantivy read ./tv
native-tantivy get ./tv 100 173
```

`build` accepts one or more JSON batches, one compact object per line, up to
256 MiB per line excluding the newline. `stream` accepts up to 32 MiB per
line and commits **each** batch to match `bench-th --stream`.
The parser holds one batch at a time, so split large corpora before sending
them. Each row has a raw indexed and stored `id` and one stored `body` with
positions. The writer uses one indexing thread, a 128,000,000-byte budget and
the default merge policy. `build` commits once at EOF. Both wait for merges.
Wall time includes JSON decoding. A failed build can leave an index directory.

`read` accepts the comparison driver's subset of `bench-th --json`. Supply
1–100,000 repeats and a positive limit per query. Clauses use `body` and
pre-tokenized terms. Multiple clauses are ORed. `term` matches one token,
`phrase` splits on whitespace and requires at least two tokens, and
`fuzzy_prefix` permits one edit, counting a transposition as one edit.
Tantivy always uses its own field norms. Other Tallyho options are ignored.

`open_ns` covers opening the index and obtaining a reader and searcher.
For each query, `exact` collects ranked hits and a count together, followed
by `top_k` collecting ranked hits alone (`total: null`). Only the first
exact search has `first_cold: true`; the OS page cache may already be warm.
`first_ns` is separate from the nearest-rank p50, p95 and p99 over repeats.
Each repeat must reproduce the first result's ordered addresses, scores and
count for that mode. Query and collector construction, validation and stored
ID retrieval happen outside the search timer.

`score ROOT` takes a single query with `allowed_ids` (up to 10,000). It
locates those IDs in the synthetic corpus and seeks each document with the
original scorer. It fails on unmatched or ambiguous IDs. The driver uses this
outside timed sections to check cutoffs when the two engines return different
IDs. Ties in one engine need not be ties in the other.

`get ROOT COUNT SEED` expects contiguous IDs starting at `d00000000`.
It uses the `bench/store.blood` schedule (seed zero for sequential reads,
1–2,147,483,646 for random reads). The limits are 100,000,000 documents
and 1,000,000 reads. After one warm-up pass it times the same keys again,
including raw ID lookup with an unscored term query, stored document retrieval,
ID checks and CRC32 over consecutive ID and body bytes. Compare `digest` with
the Blood run on the same corpus and schedule. The two native passes must agree.
