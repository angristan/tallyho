# Using the Blood API

Run the [quickstart](../examples/quickstart/README.md) to search, replace a document
and refresh a reader. [Add Tallyho to your app](../examples/quickstart/README.md#embed-the-library)
with `blood pkg add`. For a small collection, `in_memory` builds the index
without opening a directory. [Shared types](../tallyho/types.blood)
define the JSON shapes used by the [CLI](cli.md).
Check [compatibility and upgrades](compatibility.md) when changing versions.

## Pin a reader

Use one `Index` for search, previews and retrieval. This function returns
the first matching document from an existing schemaless index:

```blood
priv fn first_match(root: str, text: str) -> Option<tallyho.Document>
    needs { std.sys.Fs } fails { tallyho.Error } {
    let index = tallyho.open_index(root)?
    defer tallyho.close(move index)
    let query = tallyho.parse(text)?
    query.limit = 1
    let page = tallyho.search(index, query)?
    if page.hits.is_empty() { return .None }
    .Some(tallyho.get(index, page.hits[0].id)?)
}
```

Every successful `open_index`, `open_projected`, `empty`, `in_memory` or
`in_memory_typed` returns a linear `Index`. Arrange `defer tallyho.close(move index)`
unless you transfer ownership. The reader owns its maps or buffers.
Keep the same view across pages and previews, even if a writer commits
or compacts meanwhile.

[`open_index_parallel(root)?` and `open_projected_parallel(root, tags)?`](storage/packed.md#decode-projected-segments-in-parallel)
can divide directory decoding among workers. Projection requires an untyped
index. `try_open_index_parallel(root)?` and `try_open_projected_parallel(root, tags)?`
return `.None` on lease contention or `.Some(index)` on success. All four
need `{ std.sys.Fs, std.tasks.Tasks }` and follow the same ownership rules.
The try calls can still wait on storage.

Choose how to [follow disk commits](indexing/live-readers.md#refresh-a-disk-reader-between-requests):

- **Manual:** `reload_if_changed(root, mut index)?` works with ordinary and
  projected disk readers. It retains eligible segments across appends and
  preserves the tag selection. `false` means the manifest and pinned files
  still match. `true` means an append or full reopen succeeded. Errors
  leave the old reader usable.
- **[Skip a busy lease](indexing/live-readers.md#skip-a-contended-reload):**
  `try_reload_if_changed(root, mut index)?` needs only `std.sys.Fs`.
  It returns `.Busy` with the old view on contention. Otherwise it performs
  the manual checks and returns `.Unchanged` or `.Reloaded`.
- **[Read during reload](indexing/live-readers.md#serve-the-old-view-while-preparing-a-reload):**
  `with_reload(root, mut index) { pinned, progress => ... }` needs
  `{ std.sys.Fs, std.tasks.Tasks }`. The callback sees the old view.
  The call joins before installing changes and returns the callback value
  and a `Result<bool, Error>`. Preparation can run inline.
- **Automatic:** `open_auto_reader(root, interval_ns)?` owns an ordinary
  disk reader. `request_index(mut reader)?` borrows the current view after
  any due check. To avoid waiting for the lease, use
  [`try_check_reader(mut reader)?`](indexing/live-readers.md#refresh-at-the-start-of-a-request)
  then `current_index(reader)`. `.Skipped` means the interval hasn't elapsed.
  `.Busy` and errors keep the old view and leave the check due.
  End the borrow before the next request. Close the
  owner with `close_auto_reader(move reader)`.
- **[ANN](retrieval/ann.md#refresh-and-recovery):** `refresh_ann(root, move reader)?`
  consumes the index and graph together, including on failure. Use
  `ann_index(reader)` to borrow the paired snapshot and `close_ann(move reader)`
  to close the returned pair.

Use the same root throughout. `committed_generation(root)?` reads a
notification hint. See [reload checks](indexing/writer.md#readers-and-merges)
for file identity, rollback and compatibility rules.

For [cursor pagination](results/collectors.md), `pages(move index, query)` takes
ownership. In this case, defer cleanup on the cursor instead:
`defer tallyho.close(tallyho.into_index(move cursor))`. Borrow the reader
with `cursor_index(cursor)` between calls to `search_after(mut cursor)?`.

`stats(index)` reports the generation, segment count, live document count
and sum of segment data lengths. `bytes` includes the data regions of
all visible segments, even inline frames inside `CURRENT`, and any metadata
pages in those regions. It excludes headers, framing and manifest metadata.

`segment_file_count(index)` counts referenced external files and
`mapped_segment_bytes(index)` sums their full lengths, including headers
and checksums. Both count each [pack](storage/format.md#inline-frames-and-packs)
once, including any hidden suffix. Both exclude `CURRENT`, its inline
frames and unreferenced files, and return zero for an in-memory index.
The logical count in `stats(index).segments` can exceed the file count.
Include the matching `CURRENT` once for total snapshot bytes. A later
publication can change the manifest length while an old reader stays open.

`header(index, id)?`, `headers(index)` and `visit_headers(index, visit)`
skip stored records.
For untyped disk indexes, [project selected tags](storage/packed.md#search-with-selected-tags)
and use `hit_headers(index, hits)?` to recover complete results.
Use `get` for text and `get_typed` for typed values.
[Retrieval rules](fields/typed-index.md#retrieval)
depend on field capabilities and source retention. `verify(index)?` scans
records and search structures, including superseded rows. Opening alone
doesn't validate every data stream.

## Write and refresh

- For a schemaless `Batch`, supply nonempty stable IDs. Use `text` for
  named text, `tags` for repeatable keywords, `numbers` for signed 64-bit
  values and `stored` for an application string. Field names match
  `[A-Za-z_][A-Za-z_0-9]*`. Within a document, keep each name in one group
  and supply at most one text or numeric value per name.
- Use a [typed index](fields/typed-index.md) for a fixed [schema](fields/schema.md),
  repeated text or numbers, [field analyzers](analysis/field-analysis.md),
  [storage and fast fields](fields/schema.md#field-capabilities) or
  [registered JSON paths](fields/json-fields.md#registered-json-fields). Use `commit_typed` for a
  `TypedBatch` or [`commit_json(root, batch)?`](fields/import-json.md) for a
  `JsonBatch` of IDs and object strings. `commit_json` validates the whole
  batch before publishing upserts and deletes together. It returns the
  generation and preserves the checkpoint.
  Changing schema or incompatible analysis requires rebuilding from source.
- `commit(root, batch)?` and `commit_typed(root, batch)?` return the last
  segment ID of an atomic [transaction](indexing/transactions.md). IDs must be
  unique across documents and deletes. An upsert replaces the whole
  document. A delete hides any older version. To advance a checkpoint
  atomically, use `commit_with_payload`, `commit_typed_with_payload` or
  `commit_json_with_payload` and read `payload(index)` after reopening.
  Plain commits preserve it.
- `compact(root)?` rewrites the full live set and retries conflicts.
  `merge_latest(root, n)?` tries the newest `n` segments once.
  [Maintenance](indexing/maintenance.md) is opt-in. `maintain_report` explains
  the decision that `maintain` returns as a generation or `None`.
  `with_maintenance` and `with_maintenance_report` run one attempt alongside
  caller work and join it.
  [`with_auto_merges`](indexing/maintenance.md#automatic-maintenance-during-batch-writes) schedules checks after
  successful writes and returns a separate maintenance report.

To serve a pinned reader during publication, use
[`with_commit` or `with_writer_commit`](indexing/writer.md#read-while-a-commit-runs)
with `std.sys.Fs` and `std.tasks.Tasks`. The commit can run inline.
Both calls join before returning. Check the returned commit result before
acknowledging a write; `commit_finished` also signals failed attempts.

### Reuse a buffered writer

`open_writer` and `open_typed_writer` capture a base generation and checkpoint.
Inspect them with `writer_stats(writer).base_generation` and `writer_payload(writer)`.
The [writer](indexing/writer.md) keeps the last change per ID. `apply_operations`
buffers a group in order, leaving prior work intact if any step fails.
On a typed writer, `upsert_json(mut writer, id, source)?` buffers one
object. An invalid replacement leaves the previous change intact.
`delete_query` needs a clean buffer. Use
[`delete_query_pending`](indexing/writer.md#delete-by-query-with-pending-writes) to include buffered changes.
`delete_all` replaces pending work
with a reset; later upserts survive it.

- `commit_writer(mut writer)?` preserves the checkpoint. `commit_checkpoint`
  replaces it. Both return `Some(generation)` on publication, even for an
  empty batch. For periodic flushes, `commit_if_dirty` returns `Clean`
  without checking freshness, `Published(generation)` or `Stale`.
- On `None` from either commit or `Stale` from a flush, pending work
  remains. Reconsider it against the latest snapshot. `rollback` discards
  it locally. `refresh_writer` updates a clean writer. `rollback_and_reload`
  discards pending work only after loading a compatible base successfully.
- `prepare` stages an independent copy. Consume each linear `Prepared`
  once with `publish_prepared(move tx)` or `abort_prepared(move tx)`.
  Publication leaves the source writer's buffer and base unchanged.

### Choose JSON capabilities

An indexed `Json` field supports [path predicates](fields/json-fields.md#registered-json-fields).
Use `typed_json_scored_term` or `typed_json_scored_phrase` for [BM25
ranking](fields/json-lexical.md#rank-json-strings-with-bm25). Their constant-score counterparts are
`typed_json_term` and `typed_json_text`. By default a phrase stays within
one string. Opt into [positions across strings](fields/json-lexical.md#positions-across-strings)
to span repeated values at one path.

Set `fast: .Some(true)` on a `Json` schema field for [fast path access](fields/json-fast.md),
even with indexing or storage disabled. This selects [format 11](storage/format.md)
for the manifest and segments. Each JSON field opts in separately.
Use [`typed_json_fast_exists`](search/parse-operators.md#fast-field-presence) to match scalar values at
a path or below it. `typed_fast_exists` checks for a root object, even `{}`.
`fast_json(index, id, field, keys, kind)?` reads one row. Reuse a
`JsonFastField { field, keys, kind }` with `fast_json_stats` for the whole
snapshot, `visit_fast_json` for all query matches or a `SortKey` with
`kind: "json"`, `field: ""` and `json: .Some(selector)` for a non-root path.

## Choose a query and result

Use [parse](search/syntax.md) for ordinary syntax, [parse_typed](search/typed-parse.md)
for a schema or [parse_index](search/index-parse.md) for a typed reader's actual
analysis. `parse_index(index, text, tallyho.ParseOptions {})?` returns a
`Query`. Enable [extended operators](search/parse-operators.md) for `FAST_RANGE`
and `FAST_EXISTS`, or build clauses directly with helpers such as
[`typed_fast_range`](search/parse-operators.md#fast-ranges). Flat `must`, `should` and `not`
clauses support required, optional and prohibited matches. [Global filters](search/syntax.md#global-filters)
always apply. An empty query selects all live rows.

| Need | Call |
| --- | --- |
| Exact total and ranked page | `search(index, query)?` returns `Page { generation, total, hits }`. Each `Hit` has `id` and `score`. |
| Count a broad OR on a task pool | [`search_parallel(index, query)?`](search/execution.md#parallel-counted-or) returns the same `Page` and needs `std.tasks.Tasks`. Use [`search_parallel_cancellable`](results/collectors.md#cancel-a-search) to stop early. |
| Rank across snapshots | [`search_combined` and `aggregate_tree_combined`](results/collectors.md#rank-across-snapshots) compute shared BM25 statistics before selecting winners. |
| Only the total or only hits | [`count`](results/collectors.md#count-or-visit-matching-ids) ignores pagination. `top_k` returns the requested hits without a total. |
| Only hits on a task pool | `top_k_parallel(index, query)?` returns the same `Vec<Hit>` as `top_k` and needs `std.tasks.Tasks`. Workers can check large primary posting lists. The caller maintains the score cutoff and prunes blocks. |
| Repeat single-term searches on immutable files | [`search_cached_impacts` and `top_k_cached_impacts`](search/impact.md#reusing-a-validated-summary) can skip rechecking primary postings. This can delay corruption detection. |
| Sort or collect results | [Multiple sort keys](results/sorted.md), [collectors](results/collectors.md), [combined collection](aggregation/multi-collect.md) |
| Understand a match | [Scoring](search/scoring.md), [explanations](results/relevance.md), [snippets](analysis/analysis.md), [passages](results/passages.md) |
| Summarize all matches | [`aggregate`](aggregation/overview.md) chains levels. [`aggregate_tree`](aggregation/trees.md) runs named siblings per bucket. [`multi_collect`](aggregation/multi-collect.md) combines both with a page. |
| Inspect terms and occurrences | [Dictionary pages](results/inspect.md#page-through-a-prefix), [document term vectors](results/inspect.md#document-term-vectors-and-similarity) |

On a tree's `top_hits` spec, set `AggSpec.docvalue_fields` to up to 64
distinct typed fast field names (excluding `Json`). `Bucket.hit_fields`
then follows hit order, with each hit's fields in request order. Missing
fields have empty value lists. Set `docvalue_occurrences: .Some(true)` to
preserve repeated keyword and facet values. See the
[CLI example](cli.md#project-fields-for-bucket-winners).

## Limits and failures

| Boundary | Limit |
| --- | --- |
| CLI request on stdin | 256 MiB |
| Projected document before compression | 16 MiB |
| Framed segment / JSON manifest header plus 16 bytes | 256 MiB / 1 MiB |
| `CURRENT` with [inline frames or packs](storage/format.md#inline-frames-and-packs) | 2,240 KiB total, including at most 192 KiB of length-prefixed frames |
| Checkpoint | 512 KiB before JSON escaping; the manifest header must still fit |
| Buffered writer | 100,000 distinct IDs and 64 MiB of accounted changes |
| `parse` input | 65,536 bytes; up to 256 clauses and top-level ranges combined |
| Direct `Query` | 256 clauses; 1,024 nodes; 1,024 `tags`, `tag_filters` and `ranges` combined; 1,024 entries per `TagFilter` across both lists |
| `Aggregation.levels` | Up to 8 levels; `max_buckets` cannot exceed 100,000 |

See also the limits on [analysis](analysis/field-analysis.md),
[query planning](search/syntax.md#query-planning-limits),
[dictionary expansion](search/term-matching.md#limiting-dictionary-expansion),
[JSON](fields/json-fields.md#limits) and [aggregation work](aggregation/overview.md#limits).
File size limits do not bound working memory. Disk transactions can split
across segments. An in-memory batch builds one segment.

`Invalid` indicates a rejected request or declaration; `Limit` indicates
a resource bound. `Missing` can mean an absent index or document.
Investigate `Io`, `Corrupt` or `Unsupported` before writing again.
After `Uncertain`, reopen and reconcile the generation, checkpoint and
data before retrying. Never infer committed state from loose files.
See [recovery](indexing/transactions.md#publication-and-recovery) and the
[format guide](storage/format.md) for the on-disk invariants.
