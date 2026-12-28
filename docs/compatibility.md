# Compatibility and upgrades

**Coming from 0.11 or earlier? Upgrade all readers and writers before
the first write or compaction.**

Tallyho 0.12 through 0.16 use the same index formats, including
compressed inline runs. No rebuild is needed to move from 0.15.
Recompile embedded callers with the matching compiler and standard
library. When moving to 0.16:

- Add `Support` to exhaustive matches on `EvidenceIntent`. Upgrade
  executors and response decoders before requesting the new intent:
  a [passage hit](retrieval/conversations.md#read-the-evidence) can report
  `promoted: "Support"`. [Support clauses](retrieval/hybrid.md#check-for-local-support)
  use positions and can change rankings. The evidence check works
  independently of clause generation. `Auto` remains the default.
- [Parallel opens](storage/packed.md#decode-projected-segments-in-parallel),
  [parallel posting checks](search/execution.md#parallel-counted-or) and
  [scoped reloads](indexing/live-readers.md#serve-the-old-view-while-preparing-a-reload)
  need `std.tasks.Tasks`. Existing `search_parallel` callers can see
  additional worker activity. The serial APIs keep their signatures,
  scoring and integrity checks.
- [Automatic readers](indexing/live-readers.md#refresh-at-the-start-of-a-request)
  now support `try_check_reader`. Handle `.Skipped` (interval still
  running) and `.Busy` (check due, lease unavailable) separately.
  `with_reload` joins before returning and can wait for a writer.
  Never hold the writer lease while waiting for that call.

When moving from 0.14 to 0.15:

- Add `AnswerType` to exhaustive matches on `EvidenceIntent`. Upgrade
  query executors and response decoders before sending the new intent.
  A [passage hit](retrieval/conversations.md#read-the-evidence) can now report
  `promoted: "AnswerType"`. The option keeps `Auto` document order and
  can change [answer decisions](retrieval/hybrid.md#decide-whether-to-show-an-answer)
  and citations.
- `search` and `top_k` retain their existing signatures, ordering and
  arithmetic. [Parallel counted search](search/execution.md#parallel-counted-or),
  [parallel projected opens](storage/packed.md#decode-projected-segments-in-parallel)
  and [scoped commits](indexing/writer.md#read-while-a-commit-runs) require
  `std.tasks.Tasks`. Existing callers can keep using serial APIs.
- Use [cached impacts](search/impact.md#reusing-a-validated-summary) only
  with immutable files. An opt-in hit can defer detection of damage
  to the primary postings, including on deep pages. The ordinary
  deep-page collectors still check those postings.
- If you use [nonblocking reloads](indexing/live-readers.md#skip-a-contended-reload),
  handle `.Busy` separately from `.Unchanged`: the old reader still
  works, but the writer may have a pending update.

When moving from 0.13 to 0.14:

- The default BM25 arithmetic and fusion settings are unchanged.
  With `tantivy_f32`, [IDF rounding](search/scoring.md#tantivy-comparisons)
  can change scores and ordering. Use the same version on every executor.
- Pretrained `Auto` keeps the 0.13 evidence rules. To try the additional
  cues, send `intent: "Expanded"`. Update exhaustive matches on
  `EvidenceIntent`. Passage hits can report `preference_rank` when
  the chosen citation came from rank three or four.
- [Answer assessment](retrieval/hybrid.md#decide-whether-to-show-an-answer) now
  defaults to term support for built-in LSA and sketch model IDs when
  the vector branch is enabled and a query vector is present. Use
  `basis: "Terms"` to assess a lexical fallback or `basis: "Cosine"`
  for cosine assessment on a built-in model. Older CLIs
  can ignore `basis`. Upgrade before depending on it.
- `open_ann` remains serial. The [parallel API](retrieval/ann.md#open-large-sidecars-with-a-scheduler)
  needs a task pool. Both read THA v1 and THG v1. The CLI uses the
  parallel opener for large files when workers are available.

All five versions read 0.11 indexes unchanged. A write that saves space
by [compressing the inline frames](storage/format.md#inline-frames-and-packs)
sets `0x80000` alongside `0x40000` on `CURRENT`. A 0.11 binary refuses
that manifest. The guard can disappear on a spill or full compaction.
Keep old writers out even if one snapshot happens to be readable.
Segment files, immutable packs, THA v1 and THG v1 retain their layouts.

Update every 0.11 or older query client before relying on
[single-precision BM25](search/scoring.md#tantivy-comparisons) or
[answer assessment](retrieval/hybrid.md#decide-whether-to-show-an-answer).
The older CLI ignores unknown request fields on compatible
indexes. In particular it can return double-precision results for
`tantivy_f32: true` or omit an answer decision. Recompile embedded
callers against the new types. Opt-in `Auto` can select different
hits and citations, especially around decisions and `+` suffixes in
identifiers. The default fusion and scoring settings are unchanged.

Since 0.12, an `Auto` question such as “What did we agree?” can trigger a
comparison of the first two hits. If either inspected field exceeds
65,536 bytes, ranking returns `Limit` even at `k: 1`. A 0.11 request
that never read those fields could succeed. Use `Literal` for code
matching alone or omit `evidence` to skip these reads. The
[assessment](retrieval/hybrid.md#decide-whether-to-show-an-answer) can return
`TooLong` with a ranked page only after ranking succeeds.

Tallyho 0.11 reads 0.10 indexes without rewriting them. Once an index
has eight segments, a [small commit](indexing/transactions.md#small-commits)
can set `0x40000` on `CURRENT`. The manifest then stores inline segments,
references immutable packs, or both. Older binaries refuse this layout,
including on append. Full compaction removes this extension; other
guards and application data can still preclude a downgrade. Never infer
file names or sizes from the number of segments. Use
[`segment_file_count` and `mapped_segment_bytes`](contracts.md).

Embedding, THA v1 and THG v1 encodings stay compatible. Replacements
reuse graph slots, bulk deletions can prune links, and approximate results
can change. An edited [ANN reader](retrieval/ann.md#open-a-saved-cache) can still
pin its previous sidecar when `ann_mapped` is false. Recompile Blood
callers against the new reader, writer and graph definitions.

Tallyho 0.10 keeps the 0.9 segment, manifest, embedding and graph formats.
New [conversation indexes](retrieval/conversations.md#read-the-evidence) use passage
catalog version 2 to mark messages that continue across boundaries.
Older passage readers reject that catalog. Updating an existing version 1
index preserves its catalog and original encoding. Recompile Blood callers
for the new query, hit and message part definitions. Fusion defaults to
reciprocal ranks and preferences are opt-in. Use a 0.10 client and engine
for `fusion`, `evidence` and `promoted`.

Tallyho 0.9 keeps the 0.8 segment, manifest, embedding and graph formats.
Opening an existing index leaves it unchanged. Recompile Blood callers
for the new reader and page definitions. Large quantized graphs can
return different approximate neighbors with adaptive reranking. For
reproducible fixed-beam comparisons, set `adaptive: false` on both builds
and keep the same graph, `ef`, filters and `rerank`.

Tallyho 0.8 reads 0.7 indexes. When a packed segment contains at least
1,024 rows, a new writer can encode repeated positions in a
[dictionary](storage/postings.md#position-dictionaries). A 0.7 reader or writer
rejects the resulting `CURRENT`, including on append. To repack older
rows, compact or rebuild from source after upgrading every client.

Tallyho 0.7 also reads 0.6 indexes. When writing at least 1,024 rows with
matching fields, it can select a [mapped rectangular directory](storage/packed.md#mapped-rectangular-core)
automatically. The new guard makes 0.6 reject that manifest, including
on append. An already open reader can finish using its older snapshot.

Use a 0.7 or newer client for [grouped tags and range exclusions](search/syntax.md#global-filters),
even on an older index. **The 0.6 CLI silently drops `tag_filters`
and treats an excluded numeric range as an inclusion.** In a two-row
test it returned both teams when asked for one, and returned the row
inside the excluded range. The disk format guard cannot protect a
query against an older client on a compatible index.

This contract covers the local development line after the
[0.1.0 candidate](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/release-0.1.0.md), commit
`7124eac16ca268ffd680fa86da44e7d3b03d2310`. Keep the original data,
indexing configuration and any embedding model so you can rebuild.

## What stays compatible

| Surface | Guarantee and boundary |
| --- | --- |
| Reading an existing Tallyho index | Readers accept valid, supported [manifest and segment versions](storage/format.md) through base 11, including the legacy 1 and 2 encodings. Opening and verification do not migrate files. Unsupported versions and required extension bits fail with `Unsupported`. |
| Appending | Compatible commits preserve older segments and publish a new `CURRENT` atomically. Schema and analyzer compatibility is checked on write. Reindex to change a field's kind, capabilities or JSON projection rules. |
| Rebuilding | An untyped [scan with `commit_rebuild`](indexing/transactions.md#rebuild-from-a-source-scan) can retire all prior segments if every live ID is replaced or deleted. Omitted live IDs survive. |
| Visibility | Within one index, a later upsert replaces the entire document for that ID. A delete hides it. An open snapshot keeps its documents, generation and checkpoint across changes. Generations are local to the directory. |
| Compaction | The live documents and checkpoint survive. The generation, physical row addresses, segment boundaries, dictionary entries and serialized bytes can change. Scores that depend on physical statistics or segment-local wildcard simplification can change too. |
| Blood callers | The public functions from the candidate remain available. Recompile callers with the matching [pinned compiler and standard library](../pkgs.nix). Update exhaustive matches on `FieldKind` for `.IpMapped`; its values still use `TypedValue.Ip`. There is no stable binary ABI. |
| JSON CLI | See the ANN and `tantivy_metrics` exceptions below. Use named fields, tolerate additional response fields and check command status. Pin the version for exact output schemas, parsed query trees, error text or score comparisons. |
| Models and vectors | Readers accept embedding frames `THV` v1–3 and learned models `THL` v1. The default writer still emits `THV` v1. Preserve the exact encoder and model ID. Loading an unknown learned model version returns `Unsupported`. The index does not contain the learned model file. |

During development, future versions may require changes to callers or a
rebuild. Private types, serialized internal state, benchmark output and
row addresses are outside this contract. Keep a cursor bound to its
original snapshot. Tallyho has its own file formats. Import source
documents when moving from another engine such as Tantivy.

### Optional behavior

- [Boolean parsing and wildcard scores](search/boolean-compatibility.md) require
  `ParseOptions.tantivy_boolean`. Keep the resulting query and all its
  nodes together. `tantivy_stats`, `tantivy_norms`, `tantivy_slop` and
  `tantivy_json_positions` remain independent. [Single-precision BM25](search/scoring.md#tantivy-comparisons)
  accepts only flat term and phrase queries.
- [String term filters, unused buckets and empty metrics](aggregation/compatibility.md)
  have separate switches. In particular, `tantivy_metrics: true` now
  emits empty metric rows; check their counts and handle nulls. A client
  already using this option should check its response decoder. Dictionary
  enumeration can reveal keys outside the filtered result.
- [Mapped IP addresses](fields/schema.md#ipv4-and-ipv6-compatibility) and
  [dotted keys or inferred dates](fields/json-compatibility.md) change the stored
  schema. The original `Ip` and `Json` declarations keep their meanings.
- [Mutable memory indexes and automatic disk refresh](indexing/live-readers.md) are
  explicit APIs. A manual reader changes only on reload. Automatic refresh
  runs at request boundaries. Both reject generation rollback or changes
  to the segment IDs, guards or checkpoint at the same generation. If
  those match but valid inline bytes or pack descriptors have changed,
  readers reopen the snapshot. A [writer](indexing/writer.md) still pinned to the
  prior manifest rejects that same-generation replacement as `Corrupt`.
- [Hybrid retrieval](retrieval/hybrid.md) stores caller-supplied vectors in ordinary
  `Bytes` fields. Earlier readers may see those bytes without understanding
  their meaning. Do not let a writer unaware of the embedding replace a
  document that needs one. [Learned models](retrieval/lsa.md) are separate files.
  Readers limited to `THV` v1 can open a typed index containing newer
  frames because `Bytes` is opaque. Their embedding decoder rejects
  `F32` (v2) and `I8` (v3) with `Unsupported`. Generic `verify` cannot
  establish embedding compatibility. In a cross-version check, the CLI
  at `1a79b8c` ignored both `storage: "I8"` and `min_cosine`: it wrote
  a v1 frame and returned a negative cosine despite a positive minimum.
  Upgrade the writer and query clients before using either option.
  Keep full-precision sources if you may need to rebuild. A graph
  cache cannot restore lost precision.
- [Conversation search](retrieval/conversations.md) uses a dedicated typed schema
  and a versioned checkpoint for model widths. Its passage IDs and
  citations belong to the same snapshot. Keep the original conversations.
  Use the passage update API for edits. Older generic writers can break
  the relationship between the rows, citations and checkpoint.
- The [HNSW graph](retrieval/hnsw.md) (`THG` v1) and [snapshot cache](retrieval/ann.md)
  (`THA` v1) are independent of segment versions. Rebuild the cache
  from the typed index if the cache cannot be loaded. A read-only
  query syncs in memory; `sync-ann` writes the refreshed file.
  Version 0.8 maps immutable sidecars and enables adaptive reranking by
  default. To reproduce a 0.7 graph search, set `adaptive: false` and
  the same `ef` and `rerank`. An older CLI can silently ignore `adaptive`.
  Never truncate or overwrite a mapped file in place. Use `save_ann`
  for atomic replacement. The 0.9 [optional checkpoint](retrieval/ann.md#reuse-a-verified-pair)
  belongs in trusted application state. Losing it costs a full sync.
  The CLI continues to verify the association on each open. `AnnPage`
  can include `sign_seeds` or `filtered_slots` when those paths run.
- [Suggestions and autocomplete](results/suggestions.md) and [spelling repair](results/relevance.md#typo-tolerant-bm25-for-natural-language-queries)
  are separate requests. Existing query defaults stay the same.

## Changing versions safely

1. Stop writers and maintenance. Keep a consistent backup of the directory
   with `CURRENT`, `LOCK` and all referenced segments. Copy any model and
   the source checkpoint separately. Test the backup in a different path.
2. Run the new `th verify INDEX` before writing. Opening alone validates
   directories and selected structures; damaged records or posting lists
   can go undetected until accessed. `verify` performs the full scan.
3. Compare representative queries and stored values on the copy. Upgrade
   readers first, then writers. Confirm the application sees the expected
   checkpoint and generation before resuming ingestion.
4. To roll back, stop the new writer and restore the known-compatible
   backup into a fresh directory, or rebuild with the old writer. Replay
   changes since the backup's checkpoint. Close readers before replacing
   their root. Never clear a guard bit by hand.

The 0.2 writer (`419480d`) supports `0x01000000` for ordered
single-field segments, `0x10000` for `IpMapped` and `0x20000` for JSON
projection options, including explicit `false`. By 0.6, the writer also used
`0x02000000` for paged directories, `0x04000000` for packed directories,
`0x08000000` for impacts and `0x10000000` for rectangular directories.
Version 0.7 adds `0x20000000` for their mapped variant. Version 0.8
adds `0x40000000` for position dictionaries in packed segments.
Version 0.11 adds the [manifest-only `0x40000` bit](storage/format.md#inline-frames-and-packs).
Version 0.12 adds `0x80000` for compressed inline runs.
Appends and partial merges preserve guards for retained segments.
A full rewrite can remove a storage guard when no output segment uses
that layout. It cannot change field declarations or guarantee a downgrade.
See the [complete version table](storage/format.md#compatibility)
and the [early record-block exception](storage/record-blocks.md#downgrading).
An ordinary append trusts the current manifest for retained segments.
It cannot detect a missing guard in an externally rewritten, correctly
checksummed manifest without an earlier snapshot. Verify a restored
index before admitting writers.

## Build targets

The [Nix build](../default.nix) runs tests and checks on the host. It
cross-compiles only the requested executable. Both `target` and `opt`
are strings; omitting them selects the host and release optimization `3`.

| Build host | `target` | Status |
| --- | --- | --- |
| Linux x86-64 or ARM64 | `x86_64-linux`, `aarch64-linux` | Static musl. Built both on x86-64 Linux. |
| Apple Silicon, macOS 15+ | `aarch64-darwin` | Experimental. Verified a diagnostic arm64 Mach-O library link. |
| Same Apple Silicon host | `x86_64-darwin` | Experimental. Diagnostic x86-64 library link required full LTO. No Intel Mac compiler package. |

```sh
x86=$(nix-build --no-out-link --argstr target x86_64-linux)
arm=$(nix-build --no-out-link --argstr target aarch64-linux)
small=$(nix-build --no-out-link --argstr target x86_64-linux --argstr opt z)
wc -c "$x86/bin/th" "$arm/bin/th" "$small/bin/th"
nix-store --query --references "$x86"
```

`opt=s` optimizes for size and `opt=z` favors smaller code more
aggressively. Use `opt=3` for the default speed-oriented build.
The [target helper](../nix/target.nix) sets `BLOOD_CPU=generic`. On Linux
it uses the target's musl startup files and compiler-rt with Clang and
LLD. The build rejects an unexpected ELF architecture, a dynamic loader,
shared-library dependencies or runtime library search paths. The two
Linux outputs had no Nix store references. A copied `bin/th` needs
neither Blood nor Nix at runtime.
See the [0.16 platform checks](benchmarks/validation-016.md#linux-and-macos)
and [earlier validation reports](benchmarks/README.md#historical-measurements).

The compiler has separate [host requirements](https://github.com/grisetio/blood-nix/tree/ce933903670d402ed4b2dcd1040fa4c2501c8c09#platforms).
The x86-64 Linux compiler needs x86-64-v3. The [pinned recipe](../nix/blood.nix)
uses [blood-nix v0.6.0](https://github.com/grisetio/blood-nix/commit/ce933903670d402ed4b2dcd1040fa4c2501c8c09)
and [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25).
Keep the compiler, sealed standard library and `pkgs.blood.source`
packages together. Nix may need network access to populate its store.
The Linux standard library reseal and application builds run offline with
the local toolchain and the Blood daemon disabled.

On macOS, the [shared build settings](../pkgs.nix) select Apple's SDK
15.5 from nixpkgs and a minimum deployment target of 15.0, including for
host tests and helpers. The build uses blood-nix's Clang and checks the
executable's architecture and minimum deployment version. Intel Mach-O
assembly failed on a cross-module symbol difference when compiling each
module separately. Full LTO resolved those references in a diagnostic
library link with unresolved system symbols allowed. Neither Mac target
has been linked against the Apple SDK or run on macOS in these tests.

### Build a consumer pinned to 0.5

A Nix consumer that checks the content hash of `tallyho/` needs the
matching source. A cached store path can mask a mismatch after you
advance a local checkout. If the consumer takes `tallyhoSrc`, export
the pinned revision to a private directory and pass the repository
root. This leaves both working trees in place.

```sh
(
set -eu
src=$(mktemp -d)
trap 'rm -rf -- "$src"' EXIT
git -C "$tallyho" archive a4e9e8620ce0db9f4157d4d6237140751c4fa017 |
  tar -xf - -C "$src"
nix hash path "$src/tallyho"
nix-build --no-out-link "$consumer/default.nix" --arg tallyhoSrc "$src"
)
```

Set `tallyho` and `consumer` to the absolute checkout paths. The 0.5
library hash is `sha256-kk4F4HfWYMTU/NwGJS5yI5s8fsTDkum7fjmnULpvsIg=`.
When updating a pin, review the source changes and test the consumer
before accepting its new hash.

## Supported environment

The tested host is Linux x86-64. The same index and model fixtures also
ran through a Linux AArch64 executable under QEMU user-mode emulation.
The [cross-platform driver](../tests/cross_platform.py) swaps reader and
writer roles. It checks UTF-8 retrieval, ordered and gapped IDs, paged
postings, impacts, packed columns, mapped IDs, filtered pages, updates,
compaction, typed queries, model reuse, cosine and fused rankings, grouped passage citations,
reuse after editing an exchange, ANN sidecar synchronization and
rejection of damaged input. This covers two little-endian Linux targets.
It gives no native ARM timing, big-endian, Windows or macOS guarantee.

Run both executables on a shared temporary filesystem. On an x86-64 host
with QEMU user-mode executables on `PATH`, use the outputs above:

```sh
qemu-x86_64 -cpu qemu64 "$x86/bin/th" --help
QEMU_CPU=cortex-a53 python3 -ISB tests/cross_platform.py \
  "$x86/bin/th" "$arm/bin/th" --emulator qemu-aarch64
```

A wrapper can be passed as the second executable without `--emulator`.
Add `--previous /path/to/0.6/bin/th` to create a mixed gzip and mapped
index and verify that the older binary refuses to read or append to it.
Add `--previous-09 /path/to/0.9/bin/th` to edit, compact and reopen
a version 1 passage catalog and check refusal of version 2 by 0.9.
Add `--previous-010 /path/to/0.10/bin/th` to check sidecar
interoperability, refusal of guarded manifests without file changes
and access after a compatible full rewrite.
Add `--previous-011 /path/to/0.11/bin/th` to check migration from a raw
inline run, refusal of compressed manifests and access after compaction.
The static binaries need no target sysroot for these tests.

## Operational limits

Use a trusted local filesystem with advisory locking, stable file IDs for
`LOCK`, atomic rename, file and directory sync and Unix mapping lifetimes.
Keep the root and lock file in place while in use. Do not modify mapped
files in place. Old mappings can keep retired disk space allocated.
`Uncertain` means the manifest rename may already have succeeded: reopen
and reconcile the checkpoint before retrying. [Recovery tests](testing/stress.md)
exercise process death with a running kernel; hardware failures and
power loss remain separate risks. Checksums detect accidental damage.
Access controls, encryption, backups and authentication are the caller's
responsibility. A field hidden from retrieval can still exist in the index.

## Reproduce the migration checks

The [migration driver](../tests/migration.py) reads and rewrites mixed
legacy segments. The optional `--previous` argument checks the 0.1.0
reader and writer against compatible typed indexes, automatic upgrades,
extension rejection without file changes and a rewrite back to a
compatible layout. `--ordered` checks an index created with the earlier
flat writer before and after a full rewrite, including posting and column
guards, checkpoint retention and safe refusal of old writes. The following
commands require a full clone. They use revisions on `main` and leave the
source checkout untouched. The [migration build](../tests/migration.nix)
compiles each older CLI with the current Blood pin. It adapts nested map
mutations to the compiler's borrow checks in the temporary source copy.
It leaves the file formats, readers and writers unchanged. Use these debug
binaries for compatibility checks only.

```sh
(
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
build_old() {
  mkdir "$tmp/$1"
  git archive "$2" -o "$tmp/source.tar" -- tallyho cli
  tar -xf "$tmp/source.tar" -C "$tmp/$1"
  nix-build tests/migration.nix --no-out-link --arg src "$tmp/$1"
}
previous=$(build_old previous 7124eac16ca268ffd680fa86da44e7d3b03d2310)
ordered=$(build_old ordered 419480d716037253065133b2c2348d3d4c06f6f2)
v07=$(build_old v07 5941c50e62c11a654d7ed8784cc47e24a078e61c)
v09=$(build_old v09 b7e2892890eaa3eea6bd3f674647a31c454d1408)
v010=$(build_old v010 24b1dac0b150db1a98844a642a8bd817570979b2)
current=$(nix-build --no-out-link)
python3 -ISB tests/migration.py "$current/bin/th" \
  --previous "$previous/bin/th" --ordered "$ordered/bin/th"
python3 -ISB tests/cross_platform.py "$current/bin/th" "$current/bin/th" \
  --previous-07 "$v07/bin/th" --previous-09 "$v09/bin/th" --previous-010 "$v010/bin/th"
)
```

The format 1 and 2 writers predate the published history. If you have those
executables, run `python3 -ISB tests/migration.py /path/to/v1 /path/to/v2 /path/to/th`
to check legacy reads, mixed generations and compaction into format 3.
