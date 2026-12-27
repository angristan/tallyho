# Tallyho 0.15 validation

> Consumer checks used a separate, unpublished fast-resume branch.
> The Tallyho builds and tests run independently of that application.

A 0.14 index needs no rebuild. We exchanged indexes between both
versions on Linux and between the x86-64 and ARM64 builds of 0.15.
Embedded callers need to recompile. Check the [upgrade notes](../compatibility.md)
before using the new APIs, especially when matching on `EvidenceIntent`
or [reusing impact summaries](../impact.md#reusing-a-validated-summary).

[Revisions, build fingerprints and checks](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-015.json) ·
[Search and Tantivy](parity-015.md) · [Durable writes](foreground-015.md) ·
[Answer selection](retrieval-015.md) · [Public results](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/public-015.json)

## Which code ran

| Local revision | Purpose |
| --- | --- |
| `df4366517ea5b1d8dc9555c6354b2e3d7e224dd4` | Tallyho 0.14 baseline |
| `f358a30eb1d01ba851491e59d82611dfcaeafef1` | First integrated 0.15 engine, CLI and benchmarks |
| `ae21c0de0e2bd25ef8ab5f80b79b20cb9a211366` | Added a [deep-page regression](../../tallyho/ordered_hints_tests.blood) to the tests |
| `03ea6153bc75eef70ba0f5cfbe482d9915829184` | Same code and tests with the new [compiler pin](../../nix/blood.nix) |
| `e70b5b50adc2a5d61bf0113f6fd91f4efe116628` | Final engine: validate the impact summary before falling back to an intact primary after reusing a count |
| `a5724b643c057615528e74d213248e4840e38f0a` | Added tests for cancellation and field lengths around 64 tokens |
| `a3f4bd122cca9a546f656b10fe5c64050dc3798a` | Blood fast-resume baseline |
| `83938e80020c6ae550db51aeaac11103b443a735` | Blood fast-resume with parallel and nonblocking projected opens |
| `46337d096b1ca6b9c061aa34e134c0228e94df38` | Blood fast-resume with a shorter retry while a writer blocks the first snapshot |

The host used Blood 0.0.23 for the historical comparisons. An offline
Linux VM ran both applications with [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25)
from [grisetio/blood-nix](https://github.com/grisetio/blood-nix/commit/1184c3845963ff726629aad6be5c1450281bcdb1)
and with 0.0.24 as a control. Each pair used the same compiler, sealed
standard library and matching package sources. The compiler pin also
applies to fast-resume through Tallyho's `pkgs.nix`. The nixpkgs
revision stayed fixed. The later [blood-nix v0.6.0 tag](https://github.com/grisetio/blood-nix/releases/tag/v0.6.0)
[only adds a changelog entry](https://github.com/grisetio/blood-nix/compare/1184c3845963ff726629aad6be5c1450281bcdb1...ce933903670d402ed4b2dcd1040fa4c2501c8c09)
to the pinned revision.

We staged the inputs and invoked the tools directly. We verified the
release archive digest, local package hashes and staged files. No
upstream build attestation was available. These checks do not prove
that the published compiler was built from the tagged source. The
Linux binaries used generic CPUs, static musl, `--release --opt 3`
and LTO off. The performance studies compare revisions within each
environment; the host and guest have different compilers and I/O.

- **Engine.** At `a5724b6`, Blood 0.0.25 passed 2,439 workspace tests and
  1,697 optimized engine and benchmark tests with verdict caching
  disabled. These suites overlap. `blood check` passed and `blood lint`
  reported 22 advisories. The host passed 2,406 workspace tests and
  the same 1,697 release tests.
  On both VM compilers, 46 focused tests at `ae21c0d` and 51 at
  `e70b5b5` passed with four workers in development, one in release
  and six in release. The multiworker runs required
  [actual parallel collection](../../tallyho/parallel_query_tests.blood).
  At `e70b5b5` the host passed 2,404 workspace and 1,695 release
  tests. It also passed 51 focused tests in all three worker
  configurations. The [checksum regression](parity-015.md#deep-pages)
  failed before the fix and passed afterward.
- **Collector boundaries.** The [last two tests](../../tallyho/ordered_boundaries_tests.blood)
  cancel after cursor or scorer setup and check the next search
  against exhaustive results. A warm table must still return a late
  winner at 63 tokens. Rounding makes the 64- and 65-token runners-up
  tie, changing which ID comes second. Both VM compilers passed 11
  related tests in all three worker configurations. This was the only
  code change after `e70b5b5`; the data record the reruns under
  `boundary_tests`.
- **Embedding examples.** One extra test on 0.0.25 ran five examples
  together in development with one worker and in release with four.
  It checked [in-memory search](../../README.md#embed-the-library),
  [disk search](../contracts.md), [scoped commits](../writer.md#read-while-a-commit-runs),
  [nonblocking refresh](../live-readers.md#skip-a-contended-reload)
  and [projected opens](../packed.md#decode-projected-segments-in-parallel).
- **Optional drivers.** The [foreground driver](../../tests/foreground.blood)
  passed with one and four workers. The [update driver](../../tests/updates.blood)
  passed four tests. Five more optimized tests covered
  [LSA](../../tests/semantic_tests.blood), [hard limits](../../tests/hard_cap_tests.blood)
  and [ANN refresh, receipts and corruption](../../tests/ann_parallel_tests.blood).
- **CLI and recovery.** The host and 0.0.25 guest passed
  [280 oracle pages](../../tests/oracle.py), [140 search/top pairs](../../tests/expressions.py),
  [CLI integration](../../tests/cli_tools.py) and [recovery](../../tests/recovery.py).
  The [500-round host stress run](../stress.md) completed 12,000 batches
  from three writers, 8,000 concurrent reads and 501 compactions.
  It verified 1,060 live shipments and finished at generation 12,502.
  Ten forced exits and five damage cases passed. The kernel stayed up;
  this cannot establish behavior after power loss.
- **Tantivy.** All 27 optional [comparisons](../conformance.md)
  passed with the 0.26.2 Python binding, including checks for
  [expected JSON differences](../json-conformance.md#differences-checked-separately).
  The locked [native comparator](../../tests/native-tantivy/README.md)
  passed 13 tests. We matched 243 JSON phrase scores and frequencies.
  Both guest compilers at `f358a30`, and the host and 0.0.25 guest
  at `e70b5b5`, reproduced all 72 Tallyho score fingerprints
  from the [full ranking audit](parity-015.md#complete-rankings).
  This includes 552 query lists and 782,258,218 matches per replay.
  The native comparison was separate and still found strict reversals.
  An additional [pagination check](parity-015.md#checking-offsets)
  compared pages with slices of the exhaustive ranking.
  The [weighted queries](parity-015.md#weighted-queries) added 64
  lists and 32,607,520 matches per build on the final engine.
- **Embedded application.** Blood fast-resume passed 75 tests each in
  development and release, plus 19 release tests with one worker, on
  all three compilers. Synthetic sessions covered all 14 adapters,
  persistent indexing, partial and malformed updates, contention,
  preview, artwork, selection and refresh during input. The identifier
  check kept 43 of 51 targets first. The app uses Tallyho alone for
  search, with no inference runtime. At `83938e8` the suites had
  73, 73 and 17 tests. At `46337d0` we added two tests for a busy
  first open and the interaction between polling and confirmation
  prompts. We repeated all nine application integration checks on
  each compiler.

The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-015.json) separate the first integrated build
from the later `after_crc` checks. The OS stress run, optional drivers
and native ranking comparison used `f358a30`. We repeated the graph
replay and [foreground workload](foreground-015.md#mixed-queries-on-the-final-engine)
with both engine builds. `consumer_final` covers the last application
change. The Linux binary sizes and macOS diagnostics below use
`e70b5b5` and `46337d0`.

## Frozen retrieval checks

The [judgments](retrieval-015-plan.md) and [candidate](retrieval-015-candidate.md)
were fixed before either engine saw the study questions in a ranking
run. The [post-freeze correction](retrieval-015.md#reproduce-the-comparisons)
changed the independent passage validator. The final host build
reproduced the candidate. We also compared each VM compiler's reports
against the corresponding frozen host run, removing only timing fields.
For 0.15 this includes `f358a30` and `e70b5b5` on both VM compilers.

| Engine | Reports per build | Note pages | Conversation pages |
| --- | ---: | ---: | ---: |
| 0.14 | 48 | 1,024 | 23,296 |
| 0.15 | 88 | 2,048 | 34,944 |

Every page matched, including scores, decisions, citation order and
context. A note page is one query in one run. A conversation page is one
query for one method, layout and length. The extra 0.15 reports cover
the new options. Repeated runs reuse the same judgments.

For the three earlier fictional studies (0.12 and both 0.14 sets), the
host compared 46 controls and 48 candidate reports per study against
`f358a30`. All 282 comparisons agreed after stripping
timings and removing new false metadata fields from the control runs.
These were development fixtures.

## Public retrieval

The [public replay](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/public-015.json) covers all 3,995 exported queries
on five BEIR collections, including a separate NFCorpus development
split. These judgments measure **document ranking**. They give no
answer labels or abstention targets.

- The 0.14 baseline and `f358a30` reproduced the [0.14 follow-up](public-014.md)
  for each export in five configurations: original lexical and LSA,
  then `questions` with lexical, LSA and a 2,048-coordinate sketch.
  All 30 pairs matched the earlier ranking fingerprints, metrics,
  projection and promotion counts and index sizes.
- We also compared `auto` with `types` using the original clauses,
  identical lexical fallback and each of the three methods on 0.15.
  All 18 pairs matched on rankings and metrics. The ranking hash
  excludes the answer decision. It includes the ordered query
  results and their scores. These two comparisons cover 63,920 query
  records, counting each configuration on each side.
- After the cached-search fix, `e70b5b5` reproduced the full untimed
  reports from `f358a30` for all lexical and LSA configurations:
  another 48 reports and 31,960 query records. The public benchmark
  does not invoke either opt-in cached collector.

Each cell gives **nDCG@10 / MRR@5 / recall@100**. Lexical is the
original BM25 page. The two other columns are the `evidence` pages
with the indicated local model. Both `auto` and `types` gave these
values. See the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/public-015.json) for the other fusion rules.

| Collection | Queries | BM25 | LSA evidence | Sketch evidence |
| --- | ---: | ---: | ---: | ---: |
| NFCorpus | 323 | 0.30618 / 0.50624 / 0.23596 | 0.12508 / 0.21533 / 0.24863 | 0.26089 / 0.41295 / 0.24747 |
| SciFact | 300 | 0.66345 / 0.62328 / 0.88256 | 0.20331 / 0.15000 / 0.86433 | 0.61693 / 0.57450 / 0.87756 |
| FiQA | 648 | 0.23734 / 0.28274 / 0.50899 | 0.01356 / 0.00872 / 0.35549 | 0.16406 / 0.18390 / 0.49866 |
| SciDocs | 1,000 | 0.15102 / 0.25755 / 0.34775 | 0.02271 / 0.03205 / 0.23650 | 0.13019 / 0.21680 / 0.33992 |
| ArguAna | 1,401 | 0.46610 / 0.35817 / 0.94932 | 0.16404 / 0.09247 / 0.87081 | 0.50144 / 0.39005 / 0.96288 |
| ArguAna | 1,406 | 0.46444 / 0.35690 / 0.94595 | 0.16346 / 0.09214 / 0.86771 | 0.49966 / 0.38867 / 0.95946 |
| NFCorpus dev | 323 | 0.26752 / 0.46434 / 0.20427 | 0.09764 / 0.16873 / 0.20162 | 0.23836 / 0.42193 / 0.22682 |

ArguAna excludes the query's own document. Five judged targets are
missing. The 1,406 row counts them as zero, scaling the 1,401-query
means by 1,401/1,406. FiQA retains its 38 blank documents, including
one judged positive. The development split drops a duplicate of a
test question. LSA could not project 34 NFCorpus test and
33 development queries; the lexical fallback kept them in the
means. No sketch query lacked a projection.

## Linux and macOS

| Blood 0.0.25 static Linux executable | x86-64 bytes | ARM64 bytes |
| --- | ---: | ---: |
| `th` | 6,207,264 | 5,145,864 |
| Blood fast-resume | 10,512,848 | 8,910,936 |

The Linux executables have the expected ELF architecture and no
interpreter, dynamic dependencies, runtime search paths or embedded
Nix store paths. We used QEMU 11.1.2 with `cortex-a53` for ARM64.
On that CPU model and `qemu64`, help and the fast-resume version
matched native output byte for byte. The demo uses the wall clock.
We checked its timestamps against each process's start and end and
the six expected offsets, then required identical bytes after
replacing just those timestamps. We have no physical ARM measurements.

The [migration tests](../../tests/migration.py) and
[cross-platform exchange](../../tests/cross_platform.py) exercised nine
historical readers, guarded formats, edits and compaction. We rebuilt
v1 and v2 with 0.0.24 and the other seven with 0.0.23. All nine binaries
matched the [historical hashes](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-014.json). We also exchanged
indexes in both directions with 0.14 on both VM compilers and with
0.15 on 0.0.24. The exchange covers ordinary queries, model reuse,
cosines, passage catalogs and graph synchronization. It uses a tolerance
for floating-point comparisons.

Additional checks compared native and emulated ARM64 outputs exactly:

- On clean and updated 100K tickets and 2M ordered documents, parallel
  and cached queries agreed with serial x86-64 after removing timing
  fields. The [Tallyho page hashes](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json) matched the host.
- The four note scopes and original-length conversations matched for
  `types lexical` and `types 768 F32` after dropping timings. The
  separate encoder supplied the same frozen inputs on both platforms.
- A 32,768-session synthetic cache produced byte-identical full lists,
  3,277 keyword hits and an empty result with one and four ARM workers.
  A second test alternated x86-64 and ARM writers on 1,031 sessions.
  Both applied 64 edits, retained cached entries for a torn and a missing
  file, then removed the missing entry after repair. The two 0.14 apps
  and the 0.0.24 build of 0.15 also read every result.

We reopened the same 51,000-vector index with six segments and a
23,452,102-byte sidecar on 0.15 x86-64 with both VM compilers, 0.15
ARM64 and 0.14 x86-64 with 0.0.25. For each, the serial and parallel
openers, with and without a [receipt](../ann.md#reuse-a-verified-pair),
matched the nine page digests from the original build. Each accepted
the same receipt and rejected a flipped trailer bit in both parallel
modes. This checks the [shared segment decoder](../../tallyho/open_parallel.blood).
It gives no new million-vector speed estimate.

The [target helper](../../nix/target.nix) generated commands for both
programs on x86-64 Linux, ARM64 Linux and Apple Silicon macOS, with
both same-OS target architectures and `opt=3`, `s` and `z`: 36 evaluations.
Pinned nixpkgs rejects an Intel Mac build host. Only command generation
was checked for the size options.

For both Mac targets we verified each exported LLVM module's length
and digest against Blood's manifest. Clang 21.1.8 compiled the modules
at `-O3` on Linux. LLD linked diagnostic Mach-O libraries with unresolved
imports allowed and full LTO for Intel. We checked the target architecture
and macOS 15.0 deployment version in each header.

| Entry | Target | Modules | Unresolved imports |
| --- | --- | ---: | ---: |
| `th.main` | aarch64 | 216 | 91 |
| `th.main` | x86_64 | 216 | 92 |
| `fr.main` | aarch64 | 278 | 132 |
| `fr.main` | x86_64 | 278 | 133 |

**Neither Mac executable was linked against Apple's SDK or run on macOS.**

## Reproduce

Use the [workspace recipe](../benchmark.md#prepare-the-workspace) in
a disposable copy. Use the `03ea615` pin for 0.0.25 on either engine.
For the previous compiler use the 0.14 toolchain. Use a fresh compiler
cache per tree and keep the corresponding `pkg/` sources together.

```bash
set -euo pipefail
export BLOOD_NO_VERDICT_CACHE=1 BLOOD_THREADS=4 BLOOD_JOBS=4
export BLOOD_TEST_TIMEOUT_MS=200000
focus=(tallyho/{ordered_hints,impact,ordered_updates,ordered_sparse}_tests.blood
       tallyho/{ordered_table_bound,parallel_query}_tests.blood bench/main_tests.blood)
TALLYHO_REQUIRE_PARALLEL=1 blood test "${focus[@]}"
BLOOD_THREADS=1 blood test --release "${focus[@]}"
BLOOD_THREADS=6 TALLYHO_REQUIRE_PARALLEL=1 blood test --release "${focus[@]}"
TALLYHO_REQUIRE_PARALLEL=1 blood test
blood check tallyho cli bench
blood lint tallyho cli bench
TALLYHO_REQUIRE_PARALLEL=1 blood test --release tallyho/*_tests.blood bench/*_tests.blood
```

The 0.0.24 control used only the first three test commands. At
`a5724b6`, repeat with the following selection for the focused runs:

```bash
focus=(tallyho/{ordered_boundaries,ordered_sparse,ordered_table_bound,cancel_collectors}_tests.blood)
blood test "${focus[@]}"
BLOOD_THREADS=1 blood test --release "${focus[@]}"
BLOOD_THREADS=6 blood test --release "${focus[@]}"
```

For the earlier focused set at `ae21c0d`, start with the first
selection, omit `impact` and `ordered_updates`
and include `{concurrent_commit,try_reload,open_parallel,note_value,passage_type}_tests.blood`
under `tallyho/`. Follow
the [earlier instructions](validation-014.md#repeating-the-checks) for
the optional tests in a second copy, CLI checks, stress and
[historical readers](validation-014.md#historical-readers). For the
graph replay, use the [small fixture](ann-014.md#reproduce) with
the 0.14 builder. Run `open` and `open-receipt` with one worker and
`parallel` and `parallel-receipt` with four and one. Use the same
receipt for every reader. Damage only a disposable copy.

For public retrieval follow the [export instructions](../recall-benchmark.md#run-a-fixture)
and check every input SHA-256 against `public-015.json`. Use all three
benchmarks built with the [host settings](performance-013.md#reproduce).
Run the following from the 0.15 tree for each export. Set `old`,
`new` and `fixed` to the absolute binary paths for `df43665`,
`f358a30` and `e70b5b5`, `input` to the export, and `work` to a
fresh private directory for that export.

```bash
set -euo pipefail
reports=()
for version in old new fixed; do
  forms=(lexical lsa questions-lexical questions-lsa questions-sketch-2048)
  if [[ $version == new ]]; then forms+=({auto,types}-{lexical,lsa,sketch-2048}); fi
  if [[ $version == fixed ]]; then forms=(lexical lsa {questions,auto,types}-{lexical,lsa}); fi
  for form in "${forms[@]}"; do
    IFS=- read -ra args <<< "$form"
    out="$work/$version-$form.json"
    "${!version}" --recall "${args[@]}" < "$input" > "$out"
    reports+=("$out")
  done
done
python3 -ISB tests/recall/report.py "$input" "${reports[@]}" > "$work/checked.json"
```

The [verifier](../../tests/recall/report.py) checks the reported metrics
against the judgments. Compare `ranking_sha256` for the two historical
runs of each form and for each `auto`/`types` pair. Use the
[separate protocol](retrieval-015.md#reproduce-the-comparisons) for
answer decisions and conversation citations.
