# Typed indexes

A typed index binds one `Schema` to every generation. The same field may
encode `0` differently as `I64`, `U64` or `F64`. Checking names alone cannot
detect an accidental switch. Write a typed batch through `commit_typed` or
use `open_typed_writer` and `upsert_typed`. The engine validates the typed
values before building segments. It checks the complete schema and analyzer
again under the publication lease, including on an empty recovered manifest.
An ordinary writer cannot open or append to a typed index. A change to the
declarations, their order or source retention requires a new index.

Use `in_memory_typed(batch)` for the same field checks in memory.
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
that declaration, even when recovering an empty generation zero.

The schema selects [manifest version 5 or 6](format-v3.md). The analyzer
independently selects segment format 3 or 4. The framed manifest must fit
in 1 MiB, including the schema, analyzer, segment IDs and checkpoint.
`payload(index)` reads the checkpoint pinned with that generation.

## Retrieval

`get_typed` returns the input in its original field order when the schema
retains source. The reader re-encodes that source and compares the indexed
projection. Without retention, the reader reconstructs values from text,
tags and numbers in that order. IP addresses use canonical spelling and both
floating-point zeros decode as positive zero. In both modes,
`TypedDocument.stored` holds the document's own string, independently of
the index checkpoint.

On open, Tallyho checks indexed kinds, required indexed fields, multiplicity
and encoded keys without reading stored records. Merges check retained
source for the live rows they rewrite. `verify(index)` checks every row
in the snapshot's segments, including superseded rows, along with postings
and transducers. See [format checks](format-v3.md).

Low-level queries still take encoded values. Use the [typed query
helpers](schema.md) to encode bounds for the index's declarations. A caller
that only wants conversions can continue to use them on a schemaless index;
that mode leaves schema consistency to the caller.
