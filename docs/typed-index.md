# Typed indexes

A typed index binds one `Schema` to every generation. The same field may
encode `0` differently as `I64`, `U64` or `F64`. Checking names alone cannot
detect an accidental switch. Write a typed batch through `commit_typed` or
use `open_typed_writer` and `upsert_typed`. The engine validates the typed
values before building segments. It checks the complete schema and analyzer
again under the publication lease, including on an empty recovered manifest.
An ordinary writer cannot open or append to a typed index. A change to the
field names, kinds, order, capabilities, multiplicity, required flags or source
retention requires a new index.

Use `in_memory_typed(batch)` for the same field checks in memory. It builds
one segment without the on-disk [chunk target](transactions.md#building-segments).
On disk, `commit_typed_with_payload(root, batch, checkpoint)` publishes
a new checkpoint with all documents and deletes. `commit_typed` preserves
the previous checkpoint. Both calls can publish [several segments](transactions.md)
at once. The CLI accepts `TypedBatch` for `th commit-typed INDEX` and
`{batch, payload}` for `th commit-typed-with-payload INDEX` on stdin.

## Snapshot declarations

`index_schema(index)` returns `Some(schema)` for a typed snapshot and
`None` for a schemaless one. `index_analyzer(index)` returns the manifest's
declaration. An append can use equivalent analysis, including a different
spelling or order of synonyms that gives the same analyzed mappings.
The append leaves the original declaration in `CURRENT`. Compaction uses
that declaration, even when recovering an empty generation zero. An indexed
`Text` or `Json` field may declare its own analyzer. Append checks both
the presence of each override and its [analysis rules](analyzer-compatibility.md).

## Format selection

The highest applicable feature selects the typed manifest version:

| Version | Feature |
| --- | --- |
| 5 | Base schema, including repeated keywords and facets |
| 6 | Repeated numeric, IP or byte fields |
| 7 | [Repeated text](repeated-text.md), even if unindexed |
| 8 | [Field analyzers](field-analysis.md), `raw` with empty strings, [compounds or shingles](filter-tokens.md), [ordered filters or phrase aliases](ordered-filters.md) |
| 9 | Explicit [`stored` or `fast`](field-capabilities-design.md), [text options](text-options.md) or an [escaped facet](facet-collector.md#literal-components) |
| 10 | [Registered JSON](typed-json-design.md) with no fast JSON fields |
| 11 | At least one `Json` field with [`fast: .Some(true)`](json-fast.md) |

Through manifest 8, new segments use [format 3 or 4](format-v3.md) unless
indexed repeated text selects 7 or analysis requires 8. Formats 9–11
use the same version for manifest and segments, including delete-only
segments. Each segment mirrors the field layout. Append checks distinguish
omitted flags from explicit defaults. Reindex from complete inputs to
change capabilities.

The manifest header plus 16 bytes must fit in 1 MiB, including the
schema, analyzer, segment IDs and checkpoint. [Inline frames and pack
descriptors](format-v3.md#inline-frames-and-packs) have separate bounds.
The framed segment limit is 256 MiB.
`payload(index)` reads the checkpoint pinned with that generation.

## Projection

Each field defaults to indexed. Omitting `stored` enables retrieval when
the field is indexed or the schema retains source. Omitting `fast` enables
columns for indexed fields except `Text` and `Json`. See [field capabilities](field-capabilities-design.md)
for valid combinations and [fast reads](fast-fields.md) for duplicate handling.

The encoded typed input and its [logical projection](builder.md) must
each fit in 16 MiB. Supply up to 65,536 field occurrences, one per value
of a repeating field. Indexed fast text counts once per occurrence.
[Registered JSON](typed-json-design.md#limits) also consumes space and
occurrences for path and scalar projections. Indexed and fast access
share one projection. Fast-only JSON strings skip analysis.

On disk reads, a single-valued, non-indexed `Bytes` field with fast
access can keep values once per segment dictionary. For at least 64
distinct keys of the same width, each at least 128 bytes, the reader
stores decoded bytes and row ordinals in memory. The disk format and
public lowercase hex values stay the same. Vectors can use the bytes
directly. On Linux the reader also asks the kernel to release resident
pages after parsing or hashing a projected segment of at least 1 MiB
when the directory occupies at least seven eighths of the file and
there is no term transducer. Later record reads can fault pages back in.

## Retrieval

`TypedDocument.stored` is the application's string. `retain_source` keeps
the whole typed input, including that string, in the record. The raw
`get` result depends on the format:

| Schema | `get(index, id)` | `get_typed(index, id)` |
| --- | --- | --- |
| Through 8, no retention | Indexed groups and application string | Reconstructed indexed fields |
| Through 8, retention | Indexed groups and full typed JSON in `Document.stored`; unindexed values appear only in that JSON | Original typed input |
| 9–11, no retention | Stored fields, including stored-only values, and application string | Reconstructed stored fields |
| 9–11, retention | All fields in ordinary groups and application string | Original typed input |

`get_typed` always returns the application string in `TypedDocument.stored`.
In formats 9–11, [raw retrieval](../tallyho/selective.blood) puts stored
text and JSON object strings in `text`, literal keys in `tags` and encoded
numeric keys in `numbers`. The private record envelope stays internal.

`headers(index)` reads live IDs and projected tags and numbers directly
from the directory. It omits unstored fields, text (including fast text),
JSON and stored-only values, even with full retention. It returns no
application string or source.

Without retention, `get_typed` returns stored occurrences in this order:

1. Indexed text.
2. Tags, including fast text that has no text index. Shared text appears
   only once, in the first group.
3. Numbers.
4. Stored-only fields and stored JSON objects in their relative input order.

Reconstructed keys use canonical IP spelling and positive floating-point
zero. Repeated values survive, but the original interleaving across groups
can change. A hidden required field can make a fetched document unsuitable
for resubmission. `stored: false` controls retrieval; private records and
fast columns can still contain the data.

## Integrity checks

On open, Tallyho checks the directory against the schema, including field
kinds, multiplicity, required projected fields, key encodings, shared text
order and JSON path structure. It can do this without reading stored records.

`get_typed` checks retained source against the projection. Formats 9–11
also check the record on `get`; formats 10 and 11 replay JSON objects even for
hidden fields. Merge checks live records before rebuilding them.
`verify(index)` covers every row, including superseded rows, along with
postings and transducers. See [format checks](format-v3.md).

Low-level queries take encoded keys. Use the [typed query helpers](schema.md)
or [typed parser](typed-parse.md) with the pinned schema.
