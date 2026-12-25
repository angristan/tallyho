# Search extensions and compatibility

Tallyho uses Tantivy as a reference for [selected observable behaviors](conformance.md).
Its storage, Blood API, error types and stable string IDs are independent.
Native tests specify the behavior of each extension. Comparison guides
identify the cases checked against Tantivy and the differences that remain.

## Query execution

Keep `Query` and `Clause` backward compatible. All new request fields have
defaults. A plan resolves analyzers and validates clauses before execution.
A typed predicate must work in a nested tree and with the ordinary `occur`
rules. Zero boost suppresses scoring while preserving membership. A
non-text predicate never highlights an unrelated text field.

- `all`, `none`, `exists`, `id`, `number_range`, `tag_range` and `term_set`
  use a constant score per matching row. Term sets operate on analyzed
  terms in a field. Numeric and keyword intervals can be open at either end.
- `raw_fuzzy_prefix` takes an already lowercased string verbatim. It keeps
  punctuation, so an application can query a whitespace piece without
  generating a regex or splitting on punctuation.
- `phrase_prefix` matches an ordered sequence with a prefix in the last
  position. Prefix expansions share a per-field score and a bounded
  expansion budget. A single word reduces to a prefix.
- A `dismax` node takes the largest matching child score plus a configurable
  fraction of the others. A `constant` node replaces its one matching
  child's score with its own boost. The zero-scoring membership path must
  remain independent of score overflow.
- Filtering, ascending and descending numeric sorting, tie breaking, and
  decay precede pagination. Search, top-k, grouped results, the cursor and
  explanation must agree. Keep the unpruned scorer as the reference.

## Index and transactions

A reader is immutable. A staged writer can accumulate additions, replacements
and deletions, inspect pending work, roll it back or commit it together.
A delete by query evaluates the same generation that is checked for publication.
A stale base cannot remove a newer version of a document. A reader reload
must acquire the full new snapshot before releasing the old one.

Expose term statistics, term enumeration and postings without exposing
unstable row ordinals. Keep all limits explicit. An optional schema can
validate and convert typed application data into indexable primitives.
Honor [field capabilities](field-capabilities-design.md) on retrieval
and retain enough private data to verify and compact the index. Existing
schemaless callers keep their original representation.

## Analytics

Reuse the column and shard machinery for range buckets, date histograms
and extended numeric metrics. Trim after shard reduction and account for
every allocated group or retained sample. A reducer must reject incompatible
requests. The collector processes one segment at a time and never loads
stored text.

## Acceptance

1. Preserve older indexes, the existing JSON requests and the opt-in
   fast-resume consumer. Use generated fixtures only.
2. Reject invalid requests and malformed stored data with a typed error.
   Preserve the old view on failure and leave cleanup to the owner.
3. Compare optimized and reference search, including deletes, pagination,
   ties and legacy segments. Check a release build and report time and
   memory separately from the native test suite.
