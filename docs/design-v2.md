# Format 2 design: mapped snapshots and a query plan

The sections from “Constraints” onward record the original format 2
design goals and proposed consumer integration.

The current [format guide](contracts-v2.md) covers versions 1–11. Opening
a disk index maps immutable segments; [transactions](transactions.md)
can install several segments together. Compaction chooses the current
encoding for the existing declarations. [Maintenance](maintenance.md)
runs when requested by the host. Full compaction retries with a fresh
reader if publication loses a race.

Formats 10 and 11 support [token queries](json-lexical.md) on indexed
JSON fields. Enabling [fast JSON reads](json-fast.md) on any field selects
format 11 for the manifest and segments. Fast-only JSON preserves decoded
strings without analyzing them.

For working examples, see [reader ownership](contracts.md), [analysis](analysis.md),
[query syntax](query.md), [execution](execution.md) and [aggregations](analytics.md).
The consumer scenario below is design context; this workspace builds
the library, CLI and benchmark.

## Constraints

The picker should be able to open a large history, filter it and render the
first preview without decompressing thousands of other transcripts. The
first implementation built an index on every launch. The new path keeps
the index across launches and makes the selected document the unit of
preview I/O. No daemon is required.

The application owns the index root. The writer owns every file below it.
Never point this code at a Tantivy index. An immutable segment must never
be truncated or modified in place while mapped. A repository update, merge
or recovery can only publish a new file under a fresh generation.

## Format 2 and ownership

`CURRENT` is the visibility point. Keep the v1 envelope: ASCII `THCM` or
`THSG`, little-endian u32 version, u32 JSON size, UTF-8 metadata, data,
u32 CRC32. A manifest contains strictly increasing segment generations.
The last generation identifies the snapshot. Writers reject incoherent
manifests. Every segment is immutable, including its deletion list.

Version 2 checks the header and metadata with the footer CRC. Each dictionary
entry gives a byte range, a document frequency and a CRC for its posting list.
Each row gives a range and a CRC for its stored record. The final range is
a serialized term transducer. All offsets are relative to the data area.
Validate that the spans partition the area exactly, with no gaps, aliasing
or overflow. Verify an individual range before decoding it. A full integrity
check scans all streams and stored records. Legacy v1 uses the original
whole-file CRC and postings. The v2 writer rewrote legacy data in format 2 during compaction.

A reader opens the regular files without following final symlinks, checks
sizes, maps them read-only, closes descriptors, then releases the shared
manifest lock. Blood linear types tie the maps to `Index`; every successful
open and every transient index must be closed, including on exceptional
exits. Borrowed byte slices cannot outlive the snapshot. In-memory segments
use the same decoders over an owned byte vector. `get` resolves stable ID to
a live segment and row. Index headers expose only IDs, tags and numbers.

A write validates an entire batch before publishing. The writer syncs each
new segment and the containing directory, publishes CURRENT and syncs again.
A failure before the final rename cannot expose part of a batch. A failed
sync after that rename has an uncertain outcome. Readers never infer
committed state from orphan files.

Merge work takes a snapshot, releases the lock, and builds replacement
segments outside the writer lease. Installation reacquires that lease and
compares the current generation with the captured one. A stale merge must
discard its output. Reclaim only generations superseded by a durable
manifest. A bounded merge policy avoids repeated merging of large segments
for small appends. Explicit compaction remains available. Scheduling belongs
to a structured task scope or an application's existing background worker.

## Data path

1. Normalize Unicode words once. A persistent analyzer configuration specifies
   stemming and synonym equivalence. Writers and readers must agree; reject an
   incompatible analyzer on append. Retain the original text for highlighting.
2. Sort `(field, word)` pairs. Assign an ordinal to each. A minimized acyclic
   transducer maps strings to ordinals using sorted edge labels and subtree
   counts. Intersect it with bounded edit-distance states; a matched prefix
   admits its entire suffix interval. Check expansions against enumeration.
3. Blocks bound the work of decoding 128 rows. Keep document gaps and term
   frequencies separate from delta-coded positions. Store block boundaries,
   last document and a safe frequency ceiling. Add sparse skip entries above
   block headers. Preserve a scalar decoder as the reference for SIMD.
4. Materialize numeric columns and tag ordinals once on opening a segment.
   Missing numbers have a presence bit; zero and the lowest signed integer
   remain valid. Resolve newest-wins live rows before computing BM25 statistics.
5. The common disjunction path operates on windows and a bounded heap. A
   maximum score may exclude a window only when every unseen score is
   strictly worse than the heap's worst hit. Equal scores can still win on
   ID. When exact counts are requested, count the live union even if ranking
   that window is unnecessary. Use exhaustive collection with arbitrary
   sort, nonlinear policies or unsupported clauses. Test both collectors
   against each other across updates and compaction.

## Query and collector boundary

Keep the flat v1 request valid. A nested request uses a postorder array of
nodes. A leaf references a clause, internal nodes reference earlier nodes.
Validate indices, arity, tree size and reachability before allocating row
state. Use `and`, `or`, `not` plus optional minimum-should-match. Clause
boosts are nonnegative and finite. A phrase may have bounded ordered gaps.
A regex matches the whole normalized term using Blood's automaton engine.
Typed filters and ranges are applied before collecting. Expose both exact
pages and top-k without a total.

Recency is an explicit function of a signed numeric field, reference time,
half-life and amplitude. No query reads the system clock. Resolve score
ties with an optional descending timestamp and finally the stable ID.
Filtering, path fallback, exact OR and fuzzy AND belong to one query,
so the collector sees the final score exactly once per document.

Aggregations consume every matching live address before pagination.
Support term facets, signed numeric histograms, numeric summaries and
bounded nesting. Snippets use original UTF-8 byte spans, a bounded context
and escaped markup. Keep these APIs independent of ranking.

## Proposed first consumer

In this proposal, fast-resume keeps a separate Tallyho directory and leaves the Rust index
and version-5 cache untouched. Persist stable agent/session IDs and small
session headers, including source markers. Scan only selected sources;
preserve data on partial or failed scans. Under an application writer lock,
publish replacements and deletes together. The picker pins the same reader
for matches and previews. Refresh swaps the reader and headers together.
The native demo uses transient documents only. Keep the default unchanged
until quality, peak memory and latency justify migration.

## Proposed validation

Run an independent synthetic oracle plus the official Tantivy binding over
the same generated documents. Compare memberships, totals, ordering where
ties permit and score differences separately. Benchmark a release build
with fixed query sets, top-k and exact counts, common and rare terms, typos,
long records, cold process open, warm latency distributions and peak RSS.
Report the binding boundary, analyzer assumptions, writer settings, cache
state and any unsupported semantics alongside the numbers.
