# Compatibility and upgrades

**Upgrade all readers and writers before the first write or compaction.**
With the same schema and analysis, the writer can now choose a
[compact directory](flat.md) or [packed multi-field storage](packed.md)
automatically. A reader that understands only the original flat directory
can reject a new manifest. A reader already holding a snapshot can finish
using it.

This contract covers the local development line after the
[0.1.0 candidate](release-0.1.0.md), commit
`7124eac16ca268ffd680fa86da44e7d3b03d2310`. Keep the original data,
indexing configuration and any embedding model so you can rebuild.

## What stays compatible

| Surface | Guarantee and boundary |
| --- | --- |
| Reading an existing Tallyho index | Readers accept valid, supported [manifest and segment versions](format-v3.md) through base 11, including the legacy 1 and 2 encodings. Opening and verification do not migrate files. Unsupported versions and required extension bits fail with `Unsupported`. |
| Appending | Compatible commits preserve older segments and publish a new `CURRENT` atomically. Schema and analyzer compatibility is checked on write. Reindex to change a field's kind, capabilities or JSON projection rules. |
| Visibility | Within one index, a later upsert replaces the entire document for that ID. A delete hides it. An open snapshot keeps its documents, generation and checkpoint across changes. Generations are local to the directory. |
| Compaction | The live documents and checkpoint survive. The generation, physical row addresses, segment boundaries, dictionary entries and serialized bytes can change. Scores that depend on physical statistics or segment-local wildcard simplification can change too. |
| Blood callers | The public functions from the candidate remain available. Recompile callers with the matching [pinned compiler and standard library](../pkgs.nix). Update exhaustive matches on `FieldKind` for `.IpMapped`; its values still use `TypedValue.Ip`. There is no stable binary ABI. |
| JSON CLI | Existing requests retain their defaults when new options are omitted. See the `tantivy_metrics` exception below. Use named fields, tolerate additional response fields and check command status. Pin the version for exact output schemas, parsed query trees, error text or score comparisons. |
| Models and vectors | Readers accept embedding frames `THV` v1–3 and learned models `THL` v1. The default writer still emits `THV` v1. Preserve the exact encoder and model ID. Loading an unknown learned model version returns `Unsupported`. The index does not contain the learned model file. |

During development, future versions may require changes to callers or a
rebuild. Private types, serialized internal state, benchmark output and
row addresses are outside this contract. Keep a cursor bound to its
original snapshot. Tallyho has its own file formats. Import source
documents when moving from another engine such as Tantivy.

### Optional behavior

- [Boolean parsing and wildcard scores](boolean-compatibility.md) require
  `ParseOptions.tantivy_boolean`. Keep the resulting query and all its
  nodes together. `tantivy_stats`, `tantivy_norms`, `tantivy_slop` and
  `tantivy_json_positions` remain independent.
- [String term filters, unused buckets and empty metrics](aggregation-compatibility.md)
  have separate switches. In particular, `tantivy_metrics: true` now
  emits empty metric rows; check their counts and handle nulls. A client
  already using this option should check its response decoder. Dictionary
  enumeration can reveal keys outside the filtered result.
- [Mapped IP addresses](ip-compatibility.md) and
  [dotted keys or inferred dates](json-compatibility.md) change the stored
  schema. The original `Ip` and `Json` declarations keep their meanings.
- [Mutable memory indexes and automatic disk refresh](live-readers.md) are
  explicit APIs. A manual reader changes only on reload. Automatic refresh
  runs at request boundaries. Both now reject a generation rollback or
  conflicting metadata at the same generation. [Staged publication](writer.md)
  also checks the pinned segment list, storage guards and checkpoint.
- [Hybrid retrieval](hybrid.md) stores caller-supplied vectors in ordinary
  `Bytes` fields. Earlier readers may see those bytes without understanding
  their meaning. Do not let a writer unaware of the embedding replace a
  document that needs one. [Learned models](lsa.md) are separate files.
  Readers limited to `THV` v1 can open a typed index containing newer
  frames because `Bytes` is opaque. Their embedding decoder rejects
  `F32` (v2) and `I8` (v3) with `Unsupported`. Generic `verify` cannot
  establish embedding compatibility. In a cross-version check, the CLI
  at `1a79b8c` ignored both `storage: "I8"` and `min_cosine`: it wrote
  a v1 frame and returned a negative cosine despite a positive minimum.
  Upgrade the writer and query clients before using either option.
  Keep full-precision sources if you may need to rebuild. A graph
  cache cannot restore lost precision.
- [Conversation search](conversations.md) uses a dedicated typed schema
  and a versioned checkpoint for model widths. Its passage IDs and
  citations belong to the same snapshot. Keep the original conversations.
  Use the passage update API for edits. Older generic writers can break
  the relationship between the rows, citations and checkpoint.
- The [HNSW graph](hnsw.md) (`THG` v1) and [snapshot cache](ann.md)
  (`THA` v1) are independent of segment versions. Rebuild the cache
  from the typed index if the cache cannot be loaded. A read-only
  query syncs in memory; `sync-ann` writes the refreshed file.
- [Suggestions and autocomplete](suggestions.md) and [spelling repair](relevance.md#typo-tolerant-bm25-for-natural-language-queries)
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

The previous flat writer (`419480d`) supports `0x01000000` for ordered
single-field segments, `0x10000` for `IpMapped` and `0x20000` for JSON
projection options, including explicit `false`. This version adds
`0x02000000` for paged directories, `0x04000000` for packed directories,
`0x08000000` for impacts and `0x10000000` for rectangular directories.
Appends and partial merges preserve guards for retained segments.
A full rewrite can remove a storage guard when no output segment uses
that layout. It cannot change field declarations or guarantee a downgrade.
See the [complete version table](format-v3.md#compatibility)
and the [early record-block exception](record-blocks.md#downgrading).
An ordinary append trusts the current manifest for retained segments.
It cannot detect a missing guard in an externally rewritten, correctly
checksummed manifest without an earlier snapshot. Verify a restored
index before admitting writers.

## Supported environment

The tested host is Linux x86-64. The same index and model fixtures also
ran through a Linux AArch64 executable under QEMU user-mode emulation.
The [cross-platform driver](../tests/cross_platform.py) swaps reader and
writer roles. It checks UTF-8 retrieval, ordered and gapped IDs, paged
postings, impacts, packed columns, updates, compaction, typed queries,
model reuse, cosine and fused rankings, grouped passage citations,
reuse after editing an exchange, ANN sidecar synchronization and
rejection of damaged input. This covers two little-endian Linux targets.
It gives no native ARM timing, big-endian, Windows or macOS guarantee.

Run both executables on a shared temporary filesystem. For example, with
an AArch64 loader and libraries available at the paths in the target ELF:

```sh
python3 -ISB tests/cross_platform.py ./th ./th-arm64 --emulator qemu-aarch64
```

The tested ARM build used Blood 0.0.19
`build --target aarch64-unknown-linux-gnu --emit ir th.main -o ./arm`.
Clang compiled each LLVM IR file with the flags in `arm/MANIFEST.txt`
(`-O3`, ARMv8.2-A with dot product and LSE, FP contraction off). LLD
linked a PIE against AArch64 glibc. A wrapper that supplies a different
sysroot can be passed as the second executable without `--emulator`.

## Operational limits

Use a trusted local filesystem with advisory locking, atomic rename,
file and directory sync and Unix mapping lifetimes. Do not modify mapped
files in place. Old mappings can keep retired disk space allocated.
`Uncertain` means the manifest rename may already have succeeded: reopen
and reconcile the checkpoint before retrying. [Recovery tests](stress.md)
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
commands use local Git history and leave the source checkout untouched.

```sh
(
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
build_old() {
  mkdir "$tmp/$1"
  git archive "$2" -o "$tmp/source.tar"
  tar -xf "$tmp/source.tar" -C "$tmp/$1"
  nix-build --no-out-link "$tmp/$1/default.nix"
}
v1=$(build_old v1 archive/format-1)
v2=$(build_old v2 archive/format-2)
previous=$(build_old previous 7124eac16ca268ffd680fa86da44e7d3b03d2310)
ordered=$(build_old ordered 419480d716037253065133b2c2348d3d4c06f6f2)
current=$(nix-build --no-out-link)
python3 -ISB tests/migration.py "$v1/bin/th" "$v2/bin/th" "$current/bin/th" \
  --previous "$previous/bin/th" --ordered "$ordered/bin/th"
)
```
