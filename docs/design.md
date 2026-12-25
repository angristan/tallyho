# Tallyho design 001: the first engine

This is the original format 1 design and research agenda. The constraints
on stable IDs, exact counts and snapshot consistency still apply. The
storage layout, limits of the first query language and proposed experiments
below describe that stage of development.

For current behavior, start with the [API guide](contracts.md) and
[formats 1–11](contracts-v2.md). The [second design](design-v2.md)
introduced mapped readers, block postings and an FST. Current writers
support [multi-segment transactions](transactions.md), [typed schemas](typed-index.md)
and [maintenance](maintenance.md). See [query syntax](query.md),
[scoring options](scoring.md) and [analytics](analytics.md) for the
features that grew out of the original plan.

Registered JSON fields arrived in format 10. Format 11 adds
[fast reads by path](json-fast.md). Both support [token queries](json-lexical.md)
on indexed JSON fields. The JSON in the format 1 layout below describes
how the engine serialized metadata and documents.

**An embedded search engine in Blood.** The application owns the files,
the clocks and the ranking policy. A reader captures a particular generation.
Searching it is a pure operation. No daemon, network, background task or
runtime dependency on Rust is required.

## The constraint that drives the design

Imagine typing `migartion` into a picker as another process replaces yesterday's
transcript. The first page must have the right total, the typo should find
`migration`, and opening the selected hit must show the exact revision that
matched. A process killed mid-write must leave a usable index.

This has three consequences:

1. **Membership and ranking have distinct costs.** An exact total can require
   accounting for documents that will never make the page. A top-k algorithm
   that simply skips them cannot supply that total. Keep a membership path that
   can count batches cheaply, and bound the heap by `offset + limit`.
2. **The dictionary is shared by the corpus.** Searching a prefix walks the
   vocabulary, then its posting lists. No re-tokenization of stored documents.
   A fuzzy expansion contributes once per field even if a document contains
   many spellings. Exact text matches earn BM25 separately.
3. **A hit belongs to a snapshot.** Stable IDs name logical documents. An
   internal address identifies a row in one immutable segment. IDs survive
   compaction. Row addresses never cross a snapshot boundary.

```text
      batch of replacements + removed IDs                 query + filters
                       │                                         │
              validate and analyze                      parse to typed clauses
                       │                                         │
           field → term → rows + positions              resolve terms per segment
                       │                                         │
    writer lock ──► publish sealed segment             live rows ∩ filters ∩ matches
                       │                                         │
               replace CURRENT ─────► snapshot ─────► BM25 + boosts + exact count
                                          │                      │
                                 stored document ◄─── page of stable IDs
```

## Original library boundary

`workspace.blood` contains the library, the `th` CLI and a benchmark binary.
The CLI is a testable example consumer. It transports JSON, selects an index
root, and translates errors. It owns no search semantics. All index data
stays under the caller's root. The library uses only the Blood standard
library. `tallyho/types.blood` defines the vocabulary for all modules.

Text, keyword and signed integer fields are explicit on each document. Text
names are unique within a document. Keyword fields may have multiple values.
Numbers are single-valued. A caller can keep unindexed source metadata in
`stored`. The first format retains complete documents to allow compaction,
reindexing and previews. Treat the entire directory as sensitive.

A batch is one transaction. Reject empty IDs, duplicates, ambiguous fields
and a replacement plus deletion for the same ID. A new document with an old
ID replaces its entire predecessor. Deleting a missing ID is harmless.
`open_index` loads an isolated snapshot; call it again to refresh. `commit`
serializes writers and reads the current manifest under the lock. `compact`
rebuilds one segment using only the latest live versions. It is an explicit
maintenance operation. The host chooses when to run it.

## Format 1 and failure boundaries

```
root/LOCK                   stable inode for advisory reader/writer leases
root/CURRENT                checked, versioned list of generation numbers
root/seg-<generation>.th    immutable once referenced by CURRENT

segment payload
    [THSG][1][JSON length][JSON][posting streams …][stored documents …][CRC32]
      metadata = generation, sorted (field, term) dictionary + spans,
                 rows (id, field lengths, tags, numbers, stored span), deletes
```

Each file starts with a four-byte ASCII type: `THSG` for segments or `THCM`
for CURRENT. The version and JSON byte length are little-endian u32 values.
The last four bytes hold a little-endian CRC32 of all preceding bytes.
CURRENT has a JSON array of strictly increasing generation numbers and no
data section. An empty array records initialization before the first batch.
Offsets are relative to the data area.
The manifest only contains integers. A damaged manifest cannot point at a
caller-supplied path. Reject unsupported versions, overlong reads, invalid
offsets and invalid compressed streams. A checksum detects accidental damage;
the index directory must be trusted. Text postings use local row ordinals.
Integer and keyword values live in row metadata. Positions start at zero and
reset for each field. Each posting list and stored document has a separate
span. The builder tries gzip on JSON documents of at least 1 KiB and keeps
the compressed version when smaller. Search never needs to decode stored
documents. Metadata uses JSON in v1 for inspectability.

A reader takes a shared lease while loading the manifest and immutable bytes.
After release it owns its data, so a concurrent merge may reclaim old files.
A writer takes the exclusive lease, seals a segment to a private temporary
file, syncs and renames it, then does the same for CURRENT. **The manifest
rename is the visibility point.** Before this rename a failure can leave an
orphan; after it, a failed directory sync means the commit outcome requires
a reopen. Only this last directory-sync failure reports `Uncertain`.
A failed sync after a segment rename reports `Io`, since readers cannot
see the pending batch. Never roll back by deleting the installed segment. Only reclaim
files made obsolete by a successful compaction. A single atomic batch does
not need a second redo log.

Newest generation wins. Resolve live rows by walking newest to oldest and
remembering each ID once, including tombstones. Compute document frequencies
and average field lengths from live rows across all segments. Compaction must
preserve scores and result order. Snapshot bytes are owned in v1; the target
for larger corpora is a checked read-only map with the same offset model.

## Format 1 queries and scores

The typed interface supports required, optional and prohibited clauses,
keyword filters and inclusive integer ranges. A blank field selects all text
fields. A blank query matches every live document. Without required clauses,
at least one optional clause must match if any exist. Filters are mandatory,
never boosted. A prohibited-only query starts with all live rows.

Use BM25 (k1 = 1.2, b = 0.75) with independent field statistics and the
positive `ln(1 + (N - df + 0.5)/(df + 0.5))` IDF. N counts live documents
containing the field, including empty values. Missing fields are excluded.
The snapshot caches those totals and summed field lengths. For a phrase,
sum the individual IDFs and count overlapping occurrences as its frequency.
Exact lexical scores accumulate per field. Phrase positions must be
contiguous in one field.
Prefixes and one-edit matches have a constant contribution per matching
field. Scale each contribution by its clause boost. Higher score wins;
break ties by ascending ID. An optional integer sort orders descending,
missing values last, then score and ID. Never read the current time inside
a search. Recency and domain-specific scoring belong in explicit policies.

Exact total and page come from the same live set. Offset past the end returns
an empty page with the original total. Limit zero counts only. Avoid arithmetic
overflow on large offsets. Raw query text is data; unexpected syntax is an
error, never executable code.

## Original research agenda

| Area | First working path | Next capability and acceptance check |
|---|---|---|
| Dictionary | Sorted field/term spans, binary seeks, Unicode edit matching | Minimized FST intersected with a Levenshtein automaton. Same expansions as exhaustive enumeration including non-ASCII. |
| Postings | Bounded independent blocks, positions, variable-width integers | SIMD bitpacking, density-selected bitsets and skip levels. Scalar and vectorized decoders must agree byte for byte. |
| Execution | Exact counting, BM25, deterministic page | Process matches in windows. Compare dense bitmap and sparse cursor intersections. Enable WAND or MaxScore only with safe bounds; check against exhaustive scores with deletes. |
| Storage | Checked immutable segments, explicit compaction | Read-only maps, columnar fields, merge scheduling, independent metadata updates. Test pinned readers, interrupted writes and disk-full faults. |
| Query API | Typed clauses and a small text grammar | Nested Boolean trees, phrase slop, ranges, boosts, regex, synonyms and languages. Compare parsed queries and ranked hits to pinned Tantivy. |
| Analytics | Count and numeric sort | Facets, histograms, metrics and nested aggregations. Bound memory and verify shard reductions. |
| Consumers | Library + CLI | An opt-in fast-resume adapter could reuse a transient index per snapshot. Keep the current default until compatibility, memory and latency meet the gates below. |

Tantivy is the behavior reference. Tallyho owns its versioned format. Do not
open or modify a Rust index as Tallyho data. A future importer can target a
specific Tantivy revision; raw address, ABI and on-disk compatibility are
independent promises. Semantic retrieval can later contribute another scored
stream without changing document identity or snapshot rules.

## Evidence required before changing a default

- Use generated corpora and a slow independent model. Check query membership,
  counts, stable ordering, page boundaries, Unicode edits and phrases before
  comparing speed. Test repeated IDs, deletes and merges at different batch sizes.
- Compare with the published Rust `fr` on the overlapping query subset. Its
  scoring includes a time-dependent boost. Freeze or equalize timestamps.
  Test actual Tantivy separately for general library conformance.
- Report cold open and first query, warm p50/p95/p99 per keystroke, peak RSS,
  bytes per document, update bytes and merge stalls separately. Include 10k
  and 100k short documents, long transcripts, common prefixes, rare tokens
  and selective filters. Separate top-k from top-k with exact count.
- Test old and new readers concurrently. Corrupt framing and offsets. Simulate
  termination between each publication step. A failure must be explicit or
  expose a complete generation. Test safety before turning on automatic GC.

### Execution experiments proposed for format 1

The original proposals follow. For the implemented paths, see
[block bounds](execution.md), [dense execution](dense.md) and
[counting](count.md).

The first optimization is visible on a rare term. If one exact clause
resolves to one posting list in a segment, scan that list and apply the
filters directly. The general executor handles multiple fields, phrase
positions and exclusions. Both paths use the same heap comparator. The
differential suite exercises both paths before and after compaction.

For large disjunctions, compare a sparse union of sorted cursors with dense
windows of 2,048 rows. A window needs 256 bytes per membership bitset. A
popcount after exclusions supplies its exact count. Decode frequencies only
for scoring survivors once the storage layout separates positions. Select
the crossover from measured posting density, including the cost of clearing
scratch buffers. Never use a score threshold to prune an uncounted window.

For top-k pruning, store per-block maximum term frequency and minimum field
length. Both are conservative after deletes. Recompute the bound with live
IDF and average length, multiply by nonnegative boosts, and sum clause bounds.
Skip scoring only when the bound is strictly below the worst retained score.
Equality can still win on ID. Disable this rule for numeric sorting or an
unbounded application scoring function. Differential tests must include ties,
deleted block leaders and a late high-scoring document.

### Design references

- [Tantivy 0.27](https://github.com/quickwit-oss/tantivy/tree/67889269cae67063c372bc236b102d632a021568):
  fielded indexes, commit/reload behavior, BM25 and automaton queries.
- [Lucene 10.4 postings](https://lucene.apache.org/core/10_5_0/core/org/apache/lucene/codecs/lucene104/Lucene104PostingsFormat.html)
  and [vectorized query execution](https://jpountz.github.io/2025/10/11/vectorized-evaluation-of-disjunctive-queries.html).
- [Search benchmark methodology](https://github.com/quickwit-oss/search-benchmark-game/tree/c2b2850fdc6d0462afd5f8dce1388962b399ef6c)
  and [IResearch's block strategy](https://github.com/quickwit-oss/search-benchmark-game/blob/c2b2850fdc6d0462afd5f8dce1388962b399ef6c/engines/iresearch-26.03.1/details.json).
