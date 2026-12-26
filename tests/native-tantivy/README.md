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
pre-tokenized lowercase terms. Multiple clauses are ORed. `term` matches one token,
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

## Multi-field ticket replay

From the repository root, use release builds of `th` and `bench-th` from
the same revision. Run a small complete membership check first, then a
fresh top-20 trial:

```sh
python3 -ISB tests/multifield.py ./th ./bench-th --native native-tantivy \
  --size 511 --batch-size 64 --limit 511 --repeats 2 > tickets-check.json
python3 -ISB tests/multifield.py ./th ./bench-th --native native-tantivy \
  --size 100000 --batch-size 10000 --limit 20 --repeats 21 > tickets.json
```

The second command uses the [rectangular workload's](../../docs/benchmark.md#replay-the-rectangular-workload)
commit schedule. Seed 173 varies title and body lengths and timeout
frequency. Each body includes a unique ticket token. Both writers take the
same JSON lines, commit once per line and store every field. The driver
checks document and batch counts for both writers and the commit count
for Tantivy. Tallyho reports the resulting index generation.

`multi-stream ROOT` uses the `stream` writer settings. It expects `id`, `text` (title,
body), `tags` (repo, owner) and `numbers` (stamp), in that array order.
Tantivy indexes text with positions, indexes IDs and tags as raw strings
and uses an i64 fast field for stamp. Automatic merges can leave different
segment counts despite equal publication counts.

`multi-read ROOT` takes the `queries` and `repeats` request used by
`bench-th --json`. Supply already-tokenized lowercase terms for text
clauses. The native reader splits phrases on whitespace and looks up
tokens as supplied. The output of the Python driver includes each request
under `cases`. The seven cases cover title and body terms, an exact body
phrase, a cross-field OR, two exact tags together, an inclusive stamp
range and the OR intersected with both tags and the range. Filters
contribute zero score. Filter-only hits all tie; there is no recency sort.
The driver enables Tallyho's `tantivy_norms`.

`engines` reports process wall time, peak RSS, writer receipts, reader
open time, segment counts and logical file bytes. `queries` gives first
and warm exact and top-k timings as for `read`. Tallyho plans and returns
IDs inside its timer. Tantivy builds queries before timing and resolves
addresses to stored IDs afterward. Neither timer fetches full ticket
payloads for display. Readers follow writers without flushing OS caches.

The driver checks totals and returned IDs against the fixture and compares
collectors. Tallyho must break ties by ascending ID, so filter-only pages
must start with the first matching IDs. Tantivy may return different tied
IDs in a different order. Text hits must score above zero and filter-only
hits must score zero. The driver re-scores combined hits without filters.
When the full OR fits on one page, it checks each engine's OR scores
against the sum of its title and body scores within floating-point tolerance.

The driver reports shared IDs, strict rank reversals and absolute score
differences. When pages differ, `cutoff_audit` re-scores their union via
`th search` and `score` outside the timers. A skipped higher score in that
union fails the run, as does a skipped lower ID tied at Tallyho's cutoff.
`all_tied` means every differing ID ties at each
engine's own cutoff. The top-20 run cannot detect better hits omitted by
both engines. Inspect score differences and reversals even on success.
