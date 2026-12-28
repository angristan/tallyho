# Packed multi-field segments

The disk writer chooses a layout per chunk, including during compaction.
Use `open_index(root)?` for all fields. If queries need only a few tags,
use `open_projected` and recover the rest for the hits you display.
Both readers accept a mix of layouts.

## Search with selected tags

Suppose `title` and `content` are text fields, `topic` is a filter and
`path` is a tag you display only on the results page. Keep `topic` in the
projection and fetch complete headers after ranking:

```blood
priv fn results(root: str) -> Vec<tallyho.Header> needs { std.sys.Fs } fails { tallyho.Error } {
    let index = tallyho.open_projected(root, ["topic"])?
    defer tallyho.close(move index)
    let query = tallyho.Query {
        clauses: [tallyho.Clause { field: "content", text: "tea" }],
        tags: [tallyho.Field { name: "topic", value: "food" }],
        limit: 20
    }
    let hits = tallyho.top_k(index, query)?
    tallyho.hit_headers(index, hits)?
}
```

`open_projected(root, [])?` hides all tags. Supply up to 128 distinct
names (`.Limit` above that). Each must match `[A-Za-z_][A-Za-z0-9_]*`
and fit in 1,024 bytes. Duplicate or invalid names and typed indexes
return `.Invalid`. A valid name need not occur in the index.

Search, filters, aggregation, fast fields and `get` see omitted tags as
absent. An exact filter on `path` in the example would return no hits.
Selected tags retain their original order and repetitions. Text, numbers
and the stored string are unchanged. Projection is a read optimization;
any caller with the index can recover omitted tags.

| Header API | Result |
| --- | --- |
| `header(index, id)?` | One live ID with its visible tags and numbers. |
| `headers(index)` | All live headers in snapshot order. |
| `visit_headers(index, visit)` | Calls `visit(id, tags, numbers)` in snapshot order. Returning `false` stops the scan and counts that visit. |
| `visit_required_tags(index, names, visit)?` | Visits live IDs and the original values of the requested tags, including those omitted by projection. Untyped indexes only. |
| `original_header(index, id)?` | Restores omitted tags for one live ID. On a regular reader, follows `header`, including typed visibility rules. |
| `hit_headers(index, hits)?` | Complete headers in hit order, including duplicates. Groups projected reads by segment and row to inflate each needed tag block at most once per call. |

[Header reads](../../tallyho/index/index.blood) skip stored text. A missing ID
returns `.Missing`, including when any ID in `hit_headers` is missing.

For a source refresh, `visit_required_tags(index, ["path", "marker"])`
calls `visit(id, values)` in snapshot order with the path in `values[0]`
and the marker in `values[1]`. Copy any value you keep beyond the callback.
Supply a nonempty list using the same name rules as `open_projected`.
Each requested field must appear exactly once on every visited row:
absence returns `.Missing` and repetition returns `.Invalid`. An empty
value is valid. Returning `false` stops the scan and counts that visit.
The [scanner](../../tallyho/results/tag_scan.blood) buffers one deferred block per
requested stripe. A later block can fail after earlier callbacks ran.
Wait for the complete scan before inferring deletions.

To divide a large scan among workers, call
`visit_required_tags_range(index, names, first, end)` with the same
callback. It visits segments `first..end` (end excluded). Both bounds
must be in `0..=stats(index).segments` and `first <= end`. Use the same
open reader for every range: compaction can change segment ordinals.
Merging results in range order reproduces the serial scan.

### Decode projected segments in parallel

Full and projected opens share the same parallel decoder:

| Reader | Wait for a shared lease | Return `.None` on contention |
| --- | --- | --- |
| Full, including typed indexes | `open_index_parallel(root)?` | `try_open_index_parallel(root)?` |
| Selected tags, untyped only | `open_projected_parallel(root, tags)?` | `try_open_projected_parallel(root, tags)?` |

All four need `{ std.sys.Fs, std.tasks.Tasks }` and fail with `tallyho.Error`.
The waiting calls return an `Index`. The try calls return `.Some(index)`
on success. For example, let the caller retry a contended open:

```blood
priv fn topics(root: str) -> Option<Vec<tallyho.Header>>
    needs { std.sys.Fs, std.tasks.Tasks } fails { tallyho.Error } {
    let .Some(index) = tallyho.try_open_projected_parallel(root, ["topic"])? else {
        return .None
    }
    defer tallyho.close(move index)
    .Some(tallyho.headers(index))
}
```

Both projected calls validate tag names before trying the lease. A missing `LOCK`
returns `.Missing`; other lock errors such as denied access return `.Io`.
Once acquired, the lease protects pinning one manifest and its segments.
The caller releases the lease before decoding and owns the mappings while
workers borrow segment bytes. Slow filesystem operations can still delay
any open.

The [decoder](../../tallyho/index/open_parallel.blood) considers parallel work for
2–1,024 segments with at least two maps of 256 KiB or more. It uses up
to 12 workers, limited by task width. Other inputs and single-worker
execution stay serial. Asking for task width can start native workers.

Each batch covers at most 12 maps per available worker, up to 144 maps
in total. Tallyho balances contiguous ranges by map size,
counting each map as at least 4 KiB and at most 16 MiB. This estimate
allows for small edits and large stored records. Workers decode newest
first. A large range can contain more than 12 small maps. Between maps,
each worker checks for failures in newer ranges and stops if it sees one.
Work already in progress can finish. If several directories fail to
decode, the newest one determines the error. Opening can also fail
earlier while pinning files in manifest order. A failed open releases
the mappings and returns no partial reader.

Results retain serial row order and field visibility. Close or transfer
the linear `Index` as usual. Later commits leave it pinned until
you [refresh it](#keep-a-reader-open).

### Read or compare documents

Use `get(index, id)?` for one document or `visit_documents(index, ids, visit)?`
to borrow each document for one callback. The visitor follows caller order,
including duplicates, with the same projection and typed visibility as
`get`. Clone what you keep. The scan reuses the last record block within
a segment. Returning `false` counts that visit and skips later IDs.
A missing ID fails with `.Missing` when reached. Read and callback errors
propagate; earlier callback effects remain.

To check a batch before writing, pass complete untyped documents to
[`matching_documents(index, docs)?`](../../tallyho/index/matching.blood). It returns
one boolean per input in order, even for repeated IDs. Missing IDs give
`false`; typed indexes return `.Invalid`. The comparison includes omitted
tags, numbers, text and the stored string. Field order and repetitions
matter. It groups reads by segment and row and skips the record when the
header already differs.

### Count a tag or show recent hits

With one exact tag and no clauses, nodes, allowed IDs, `tag_filters` or ranges,
[`count`](../../tallyho/results/collect.blood) uses the internal `count_tag` shortcut.
It counts each live matching row once, even for repeated values. On an
all-live segment with one dictionary value, the ordinal count gives the
answer for that value. An omitted tag always gives zero.

For a newest-first page, use `Query { tie_break: "stamp", limit: 20 }`
with an optional exact tag. You can also add [grouped tag filters and
numeric ranges](../search/syntax.md#global-filters). After validation, `search`, `top_k` and
`search_cancellable` can use the [recent-page scan](../../tallyho/results/recent.blood)
with any numeric `tie_break`. Clauses (even `all`), nodes, an explicit
`sort`, an allowed-ID list, multiple exact `tags`, `weight_by_field` or
decay select other plans. Ranges on a live set of at most 64 documents
use the general plan. `search_exhaustive` bypasses this shortcut.

Scores are zero. The largest value per row sorts first, missing values
last, then ID ascending within ties. The scan counts live matches before
pagination, even for a zero limit. It compares the minimum values of the
first and last populated 64-row pages. If the last minimum is higher,
it scans backwards. Otherwise it scans forwards. This choice affects
how quickly the heap fills with competitive hits. The scan can skip
ranking a page whose upper bound falls strictly below the cutoff.
Equal values still compete by ID. Once a constant page ties the cutoff,
the scan can compare literal IDs directly. Numbered and prefix-compressed
rows keep their usual comparison rules. The [recent results benchmark](../benchmarks/methods/search.md#recent-results)
exercises ordered, scattered and tied values.

### Keep a reader open

Resolve hits against the snapshot that ranked them. Between requests,
call `reload_if_changed(root, mut index)?` with the original root. It
returns `false` only when the manifest and pinned segment files match.
Missing file stamps or changed files force a full reopen, which returns
`true` on success even at the same generation. A missing listed segment
returns `.Corrupt`. [Refresh](../indexing/live-readers.md#refresh-a-disk-reader-between-requests)
preserves the tag selection across appends and reopens. Failure leaves
the old maps usable.

Read `stats(index).generation` and `payload(index)` from that snapshot.
Other open readers stay pinned until reloaded or closed. To change the
selection, open another reader. Use `compact(root)?` for a full rewrite;
the merger rejects projected input to avoid dropping omitted tags.

## How the writer chooses a layout

[Packed output](../../tallyho/storage/packed_storage.blood) requires an untyped disk
chunk with the default `Analyzer {}`, at least 64 documents and at least
two text fields per document. Empty text counts. UTF-8 IDs may vary in
length and order. In-memory indexes keep the ordinary layout. A chunk
outside these conditions uses the general writer or, when eligible, the
[flat single-field layout](flat.md).

The writer packs a gzip-compressed [layout 3 directory](format.md)
unless the chunk qualifies for the [rectangular directory](../../tallyho/storage/column_directory.blood).
That variant requires all of the following:

- 512–65,536 documents, no deletes and at most 1,048,576 field/term pairs.
- Every row has the same names in the same order within each group:
  2–16 text fields, 0–16 numbers and 1–16 tags. Names are unique across
  the row and each fits in 64 bytes.
- Each tag value fits in 2,040 bytes. Summing the byte length plus two
  bytes for every tag value in the chunk gives at most 16 MiB.

For example, 513 rows with `title`, `content`, `topic` and `path` can
qualify. With at least 1,024 qualifying rows, the writer first tries a
[memory-mapped core](#mapped-rectangular-core). This trades some disk
space for faster opening. If the mapped directory exceeds its budget,
the writer retries with a gzip core. Omit `path` on one row, repeat
`topic`, or include a delete in the chunk and the writer keeps the
packed row directory. A missing second text field rules out both
packed layouts.

For packed chunks of at least 1,024 documents, the [builder](../../tallyho/index/builder.blood)
also tries [position dictionaries](postings.md#position-dictionaries) on full
blocks of long positional lists. This choice is independent of the directory
layout and record compression. Short lists and unprofitable blocks keep
their ordinary encoding.

The [writer](../../tallyho/writer/transaction.blood) targets 16 MiB of input per
chunk. The expanded directory has a separate 16 MiB ceiling, including
tag stripes, block headers and the stripe count and footer. Both the
stored and expanded directories must fit alongside the data and 16 bytes
of framing in a 256 MiB segment. On a construction `.Limit`, staging
bisects the documents and deletes and retries each half, checking layout
eligibility again. A single item that still exceeds a limit fails with
`.Limit`. The untyped document's JSON size and its encoded record each
have a 16 MiB limit.

## Wire format and compatibility

The [frame version](../../tallyho/storage/analysis_format.blood) uses base 3 with
these required bits. No other extensions are valid on a packed segment.

| Guard | Meaning on a segment |
| --- | --- |
| `PACKED_FORMAT` (`0x04000000`) | Packed directory, including the rectangular variant. |
| `SPLIT_FORMAT` (`0x10000000`) | Rectangular core and separate tag stripes. Requires `PACKED_FORMAT`. |
| `MAPPED_TABLE_FORMAT` (`0x20000000`) | Directly readable rectangular core. Requires `SPLIT_FORMAT` and `PACKED_FORMAT`. |
| `PATTERN_FORMAT` (`0x40000000`) | Allows position dictionaries. Requires `PACKED_FORMAT`. |
| `RECORD_FORMAT` (`0x200`) | At least one stored-record block, independent of tag compression. |

`CURRENT` must cover each packed segment's guards and can also carry
guards for other layouts. Unsupported combinations return `.Unsupported`;
missing manifest coverage returns `.Corrupt` on open. The manifest bits
also protect against older writers that read only `CURRENT` before
appending. Appends and partial merges retain old guards. A full rewrite
recomputes them from its output and can select packed storage again.

The writer sets `PATTERN_FORMAT` when it emits a dictionary block.
A flagged list without this segment guard returns `.Corrupt` when read.
Use `verify(index)?` to check even the lists no query has opened.

Before downgrading, rebuild from source with a compatible writer or fully
rewrite with a writer that reads the existing guards and emits only
supported layouts. Disabling `WRITE_RECORD_BLOCKS` leaves packed record
blocks and position dictionaries enabled. Verify with the target reader
before resuming writes.

### Directory and tag stripes

In the gzip layouts, the 12-byte frame prefix precedes the generation
(u64), expanded core length (u32) and gzip core. Fixed-width integers
are little-endian.
Publication patches the outer generation. Open checks the gzip size
trailer, exact expanded length (32 bytes to 16 MiB) and zero generation
placeholder before restoring the outer generation. A packed row directory
ends here and uses the ordinary row and term decoder.

The gzip rectangular core starts with a 32-byte header: generation, postings
end, FST length and CRC32, row count, term count and layout marker `1`
(u64 then six u32s). It groups ID and record lengths, flags, CRCs and ID
bytes, then text lengths by field and numeric values by column. Each
64-row numeric page stores a minimum and a delta width of 0–8 bytes;
constant pages need no delta bytes. Terms are grouped by field, with
lengths, document frequencies, CRCs and concatenated vocabulary. The
reader retains compact tables and builds owned fields on demand.

In both rectangular layouts a one-byte tag count follows the core.
Each [tag stripe](../../tallyho/storage/tag_storage.blood)
starts with a length-prefixed name and a one-byte dictionary count.
A final u32 gives the offset of the tag count from the directory start.

- **1–255 distinct values:** store length-prefixed keys in first-use order,
  then one zero-based byte per row. Open checks unique keys, ordinal
  bounds, first-use order and coverage even for omitted tags. A projected
  reader keeps omitted keys and reads codes from the map.
- **256 or more distinct values:** write count zero, then independent gzip
  blocks of 128 rows, with a possibly shorter last block. Each has u32
  raw and compressed lengths followed by compressed length-prefixed
  strings. The raw limit is 256 KiB per block. Open decodes selected
  columns and checks bounds and size trailers for skipped blocks.
  Complete headers validate every value in each omitted block for the
  requested row group and copy only the requested rows' values.

Other layouts already decode row tags at open. When a projection omits
tags, the reader retains the originals for recovery and legacy record
validation. Only rectangular storage can skip tag block inflation.

### Mapped rectangular core

The [mapped layout](../../tallyho/storage/mapped_table.blood) keeps the record
addresses, field lengths and numeric pages in the same order as the
gzip rectangular layout. A fresh reader can use the mapped ID bytes
and term dictionary directly. Byte offsets below start immediately
after the 12-byte frame prefix.

| Byte | Field |
| ---: | --- |
| 0 | Segment generation, u64 |
| 8 | Core length plus the shared prefix length times row count, u32. This counts against the expanded budget. |
| 12, 16 | FST length and CRC32, two u32s |
| 20, 24 | Row and term counts, two u32s |
| 28 | Layout marker `2`, u32 |
| 32 | End of postings relative to the data region, u32 |
| 36 | Shared ID prefix length in bytes, u8, then that many UTF-8 bytes |

Each record address gives the length of its ID suffix. The writer
shares up to 255 bytes and leaves at least one complete scalar in
each suffix. Open validates the prefix, concatenated suffix bytes
and every scalar boundary. Lookups can compare bytes without copying
the entire ID column. Record checksums still bind the **full** ID.

The field names and term counts follow the columns. Next comes a table
with one checkpoint per group of 16 terms, plus a final checkpoint even
for an empty vocabulary. Each contains three little-endian u32s: offset
of the next triple in the core, cumulative posting bytes and cumulative
term spelling bytes. Each term then contributes three canonical unsigned
varints: spelling length, posting length and document frequency. An
array of posting CRC32s and the concatenated spellings finish the core.
The final checkpoint locates the start of the CRC array.

Open checks checkpoint bounds and coverage. Looking up an ordinal
decodes the whole group and checks its end against the next checkpoint.
Reading a spelling checks its UTF-8. Before returning a term or using
it as a regex match, suggestion or preview token, the reader checks that
the FST maps it to the same ordinal in that field. Full verification
replays every triple, including the groups no query visited, and checks
spelling order within each field and agreement with the FST.

### Stored records and integrity

Both packed layouts try [record blocks](../../tallyho/storage/record_blocks.blood)
of 2–8,192 whole records totaling 512 bytes to 16 KiB before compression.
The writer keeps a block only if it beats standalone storage after
overhead. Oversized records, singletons and unprofitable runs stay
standalone, with individual gzip when it saves space on records of at
least 512 bytes. A point read can inflate a whole block. Traversals can
reuse one block; the snapshot keeps no record plaintext cache.

The frame CRC32 covers the prefix and stored directory, including stripes.
Open checks directory structure, ID boundaries, physical spans and the
FST checksum. Gzip layouts also check the whole vocabulary at open.
Posting lists and records have separate CRCs;
record blocks check compressed bytes and each member's ID-bound CRC.
Run `verify(index)?` to check all postings, records, the canonical FST and
even skipped tag blocks. A damaged gzip payload behind a valid frame CRC
can otherwise surface only when a complete header needs that group.

See the [packed](../../tallyho/postings/packed_tests.blood),
[rectangular](../../tallyho/storage/column_directory_tests.blood),
[mapped](../../tallyho/storage/mapped_table_tests.blood) and
[projection](../../tallyho/storage/tag_storage_tests.blood) tests for mixed layouts,
reader parity, reloads and corruption cases.
