# Storage contracts: formats 1–11

Use the [public API](contracts.md) to read and update an index. This guide
explains which versions can occur together. The [v2 design](design-v2.md)
records the move to mapped snapshots. Format numbers describe files,
independently of the Blood toolchain or library release.

## Which version will I get?

`CURRENT` describes the snapshot. Each segment frame describes its own
encoding, whether it lives in `CURRENT`, a pack or a standalone file.
Readers check both against the declarations. For new writes,
the highest applicable feature determines the manifest. Segment selection
uses the metadata needed to represent that feature.

| Format | Manifest | Segment |
| --- | --- | --- |
| 1 | Legacy JSON array of generation IDs | JSON metadata, [original postings](postings.md), whole-file CRC |
| 2 | Legacy object with segment IDs, analyzer and payload | JSON metadata, [block postings](blocks.md), [term transducer](fst.md), separate checksums |
| 3 | Schemaless default with no explicit tokenizer | [Binary directory](format-v3.md) and compact short posting lists |
| 4 | Schemaless with an explicit tokenizer | Position extents for [tokenizer](tokenizer.md) output |
| 5 | Base [typed schema](schema.md), including repeated keywords and facets | Uses 3 or 4 |
| 6 | Repeated numeric, Boolean, date, IP or byte fields | Uses 3 or 4 |
| 7 | [Repeated text](repeated-text.md), including unindexed declarations | 7 for indexed repeated text; otherwise 3 or 4 |
| 8 | [Per-field analysis](field-analysis.md) or a default `raw` tokenizer that emits empty strings | 8 for either feature |
| 9 | Explicit [capabilities](field-capabilities-design.md) or [text options](text-options.md), including defaults, or `FacetEscaped` | 9 with the field layout |
| 10 | [Registered JSON](typed-json-design.md) without fast JSON access | 10 with layout and JSON path data |
| 11 | At least one [fast JSON field](json-fast.md) | 11 with layout and JSON path data, including fast-only projections |

The table lists base versions. [Compound splitting or shingles](filter-tokens.md)
on the default or any field require base 8 or later and the `0x100` flag
on both manifest and segment versions (e.g. `0x108` on base 8). Explicit `index_option` or
`fieldnorms` requires `0x400` on both versions, with base 9, 10 or 11.
An [escaped facet](facet-collector.md#literal-components) requires `0x800`
on both versions with the same base restrictions.
[Ordered filters or phrase aliases](ordered-filters.md) require `0x1000`
on both versions with base 8 or later. [Greedy compounds](filter-tokens.md#choosing-a-compound-rule)
add `0x4000` alongside `0x100`. A segment using a
[JSON path dictionary](format-v3.md#json-path-dictionary) sets `0x2000`
on base 10 or 11. The manifest retains this guard on partial rewrites,
independently of the [record block](record-blocks.md) flag `0x200`.
Older readers reject unsupported extensions. See the [binary layout](format-v3.md#metadata).

Versions 5 and 6 exist only on manifests. For segments 3 and 4 the
explicit tokenizer selects 4. Formats 9–11 also apply to delete-only
segments. [Manifest selection](../tallyho/storage.blood) and
[segment selection](../tallyho/directory.blood) enforce these distinctions.

Appending preserves older compatible segments. Compaction rewrites live
rows using the current encoding for the existing declarations. It can
produce several segments. To change schema, retention or incompatible
analysis, rebuild a separate index from the original documents.
[Schemaless JSON](json-fields.md) uses ordinary fields. Formats 10 and 11
keep registered JSON paths in the row projection. Both support
[BM25 term scoring](json-lexical.md) on indexed JSON paths.

## What opening checks

`THCM` identifies a manifest and `THSG` a segment. Both start with the
magic bytes, a little-endian u32 version and a u32 header length. A
segment ends in a little-endian CRC32. Format 1 covers all preceding
bytes. From format 2, the footer covers the prefix and header; data
ranges have separate checks. Segment offsets are relative to the data area.

A plain manifest has a JSON header followed by its CRC32. With `0x40000`
the JSON is followed by [inline frames or pack references](format-v3.md#inline-frames-and-packs)
and a BLAKE3 digest. `0x80000` additionally marks a zlib-compressed
inline run. Referenced `THPK` files carry their own digest.
Opening checks both the pack contents and the digest in `CURRENT`.

The reader checks framing, sizes, declarations and directory structure.
Opening maps immutable files under a shared lease. Reads can discover
damaged postings or records later. Run `th verify INDEX` or `verify(index)?`
for a full scan. Checksums detect accidental damage. Keep the directory
trusted and never edit, replace in place or truncate mapped data.

## How the v2 interfaces evolved

- **Postings.** The private `encode_blocks` layout uses groups of up to
  128 rows, with frequencies separate from position deltas. `block_counts`
  reads frequencies and final positions; `skip_blocks` selects a half-open
  row range. `block_bounds` exposes first row, last row and maximum frequency.
  `decode_blocks` also reads positions. `encode_list` can now select a
  compact header. See [block layouts](blocks.md).
- **Dictionary.** `encode_fst` maps sorted field and term pairs to ordinals.
  `fst_expand` handles term, prefix and fuzzy lookup. Format 1 keeps the
  sorted dictionary fallback. See [edit distance](distance.md).
- **Ranking.** `search` and `top_k` try competitive scoring and fall back
  to `search_exhaustive` for unsupported plans. A bound equal to the heap
  threshold can still win on ID. Exact pages must count skipped scoring
  candidates. See [execution](execution.md) and [nested queries](nested-execution.md).
- **Columns and results.** Tag and numeric filters can use columns without
  fetching stored text. [Fast fields](fast-fields.md) expose value access.
  Aggregations return buckets with paths; [repeated values](analytics.md)
  can put one document in several buckets. [Snippets](analysis.md) refer
  to the original text with byte spans and escaped HTML.

These codec helpers are private. Applications own the linear reader and
any prepared transaction. See [resource cleanup](contracts.md#pin-a-reader)
and [buffered writes](writer.md).
