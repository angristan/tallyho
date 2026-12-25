# Independent field capabilities

**Proposal, unimplemented.** Let each typed field opt into document retrieval
(`stored`), matching (`indexed`) and column operations (`fast`) independently.
A ranking signal could sort hits without appearing in fetched documents or
accepting range queries.

## Current constraints

[`project_typed`](../tallyho/schema.blood) validates all occurrences, skips
unindexed fields and optionally serializes the whole input into `Document.stored`.
Without source, [`get_typed`](../tallyho/typed_index.blood) reconstructs text,
tags, then numbers. [`build_columns`](../tallyho/columns.blood) derives columns
from row tags and numbers. Both predicates and fast readers use them.
[Merge](../tallyho/merge.blood) rebuilds live rows from `stored_document`.
Dropping indexed text from that record without another source would break
compaction.

## Proposed schema

Keep `indexed: bool = true`. Add `stored` and `fast` as `Option<bool>`
defaulting to `.None`, omitted from JSON when absent. Preserve explicit
`false`. Any explicit new option selects the new contract for the index.

```json
{"fields":[
  {"name":"body","kind":"Text","stored":false},
  {"name":"rank","kind":"U64","indexed":false,"fast":true},
  {"name":"note","kind":"Text","indexed":false,"stored":true},
  {"name":"label","kind":"Keyword","multiple":true,"fast":false}
]}
```

- Infer `stored` from `retain_source || indexed`, and `fast` from
  `indexed && kind != Text`. Thus `rank` is fast-only and `label` is
  retrievable and searchable. With no new options preserve today's behavior,
  including the retention requirement for unindexed fields.
- Reject all three off. `retain_source` keeps the entire input; reject
  explicit `stored:false` with it. The application string `TypedDocument.stored`
  always survives. Flags cannot redact data the application puts there.
- Allow all seven nonempty combinations for every kind. An analyzer requires
  indexed `Text`. Validate names, types, finite values, facets, required fields
  and multiplicity before routing. Apply encoded key limits to indexed **or**
  fast non-text keys, including hex expansion for `Bytes`. Bound raw fast text
  by document size, independently of term limits.

## Proposed projection and reconstruction

1. Compile field ordinals, effective flags, analyzer slots and required sets
   once per schema. Share one private projection across memory, batch,
   buffered writer and merge. Carry it through chunk sizing and flush.
   Reject new schemas in standalone `typed_document`: a schemaless `Batch`
   loses the flags. Stop routing `upsert_typed` through that adapter.
2. Put non-text keys in row sequences once for `indexed || fast`. Include
   repeated fast-only numbers in `repeated_fields` and row validation.
   Build one shared column per such field. Indexed-only columns remain
   internal predicate data; `fast:false` disables public column operations
   without promising RAM savings. Keep numeric packing, distinct tag ordinals
   and all original key occurrences in rows.
3. Analyze only indexed text. Preserve repeated-value gaps, lengths, extents,
   `value_order` and field analyzers. For fast text add a sparse directory
   section per field ordinal with increasing row IDs and counted raw UTF-8
   strings per row. Build row offsets into those values. Preserve order,
   duplicates and empty strings. When both indexed and fast, resolve record
   text from this column by row and occurrence to avoid a second copy.
4. Keep a private record decoder for merge and verification. Retain indexed
   non-fast text there even when `stored:false` for reanalysis. For selective
   storage append a counted sequence of `(field ordinal, typed value)` for
   stored-only fields in input order. With full retention reuse the existing
   source JSON instead. Merge from all private streams, including fast-only
   values. Never rebuild from public hits.
5. Filter public `get` to stored fields, mapping stored-only values to ordinary
   groups. `get_typed` returns stored projected text, tags and numbers in
   existing group order, then stored-only occurrences in input order. Decode
   projected keys canonically (IP spelling, positive zero); retain duplicates
   even for keywords. Full retention restores original order and spelling.
   Partial results may omit required inputs and cannot generally be resubmitted.
   `stored:false` controls retrieval, **not erasure**: indexes, fast reads
   and private rebuild data can expose values.

## Proposed query checks

Resolve names against the pinned schema before execution, even on an empty
snapshot or zero-limit request. Under the new contract return `Error.Invalid`
for unknown names, incompatible kinds or disabled operations. Valid fields
absent from a row keep existing missing semantics.

| Operation | Requires |
| --- | --- |
| Text, phrase, expansion, postings, fieldless text candidates | Indexed text |
| Exact, range, exists, `Query.tags`, `Query.ranges` | Indexed, matching kind |
| Snippets, passages and helpers returning original text | Stored and indexed text |
| Fast reads, visits, stats, sorts, tie breaks, decay, value aggregations | Fast, matching kind |
| Filter buckets | Indexed predicates; validate nested metrics separately |

Share checks across [`plan_configured`](../tallyho/search.blood), typed
helpers and parsers, raw selectors, sorted search and collectors, including
nested requests and optimized count/visit paths. Preserve lenient diagnostics.
Never infer permission from column presence or scan records as a fallback.
Change `typed_aggregation` to require `fast`. Keep existing numeric selectors
and per-document term deduplication. Typed fast reads preserve numeric, IP
and byte duplicates; keyword and facet reads stay distinct in first-seen
order. Initially expose fast text via `.Typed`, visits and stats only (raw
byte ordering, existing cardinality budgets). Keep it separate from `.Keyword`.

## Proposed format and integrity checks

- Leave versions 1–8 and their selection unchanged. Typed manifests start
  at 5, advance to 6 for repeated numeric/IP/bytes, 7 for repeated text
  and 8 for field analysis or `raw_empty`. Segments independently use 3/4,
  7 for indexed repeated text or 8 for analysis; legacy 1/2 remain readable
  under existing rules. No segment 5/6. Keep the old path free of new row
  bytes, per-hit lookups and extra copies.
- Reserve **manifest and segment 9** for explicit options, including empty
  manifests and delete-only segments. Extend the v8 directory with the sparse
  text section and use a new record discriminator for selective decoding.
  Carry an explicit format flag in metadata. Update [framing and manifest
  selection](../tallyho/storage.blood) and [directory codecs](../tallyho/directory.blood),
  including exact v8 branches. Preserve v8 analyzer semantics and checksums.
  Reject schema/version mismatches and mixing pre-9 segments into 9 as
  corrupt. Older readers reject 9 as unsupported.
- Compare option presence and values in `same_schema`, alongside field order,
  retention and equivalent analysis. Recheck under the publication lease,
  including recovery at generation zero. Changing flags requires reindexing
  from complete input. No silent upgrades on append or compaction.
- At open, extend `check_schema_rows` to validate permitted streams, key
  encodings, ordinals, counts, multiplicity, required projected fields and
  agreement of shared text occurrence counts without reading records. Count
  each logical occurrence once. Bound allocations before decoding (65,536
  occurrences, 16 MiB document, 1 MiB manifest, 256 MiB segment). On fetch,
  live merge and `verify`, validate record-only fields and cross-check
  retained source by reprojection. `verify` covers superseded rows too.
  Map malformed persisted data to `Error.Corrupt`.

## Open decisions and suggested tests

Decide whether fast text needs lexical sorts and terms buckets at launch,
and whether selective retrieval must preserve interleaving and exact spelling
across kinds. The latter requires order metadata and original values.

- Exercise all combinations, omitted versus explicit defaults, retention,
  required/multiple fields and invalid analyzers across memory, commit,
  buffered writes, reopen, replacement, deletion and compaction.
- Compare raw and typed query paths, including empty indexes, nested filters,
  fieldless phrases, missing versus empty text, duplicate tags, canonical IPs
  and repeated ranges whose endpoints match different occurrences.
- Round-trip fixtures through 8 unchanged. Test stale writers, empty recovery,
  downgrade attempts, malformed ordinals/counts, damaged records and source
  mismatches. Verify search and fast reads avoid record I/O.
- Compare index size, open allocations and query throughput in release builds
  for unchanged schemas; measure fast text memory separately.

## Separate follow-on: typed JSON

Later add `FieldKind.Json` and a matching typed value carrying validated
object source. Reuse [JSON path semantics and bounds](json-fields.md).
Scope internal keys by declared field ordinal plus encoded path components;
expose helpers taking `(field name, decoded path, …)` so two JSON fields
can share a path and literal dots remain unambiguous. Gate path matching
on the parent's `indexed` flag and retrieval on `stored`. Design path types,
fast columns, parser syntax and a separate version gate before enabling them.
Leave `json_document` and existing schemaless helpers unchanged.
