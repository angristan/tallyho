# Tallyho 0.16 validation

> Consumer checks used a separate, unpublished fast-resume branch.
> The Tallyho builds and tests run independently of that application.

**A 0.15 index needs no rebuild.** Both versions read and updated
each other's indexes on Linux. Embedded callers need to recompile.
Check the [new enum case and scheduler requirements](../compatibility.md)
before using support clauses or parallel reads. Run `th verify INDEX`
for a full integrity check. Even [ordinary collectors](../search/impact.md#reusing-a-validated-summary)
can use only the impact summary for the first 32 hits on eligible
fully live snapshots.

[Build and test results](validation-016.json) ·
[Opening, queries and Tantivy](parity-016.md) ·
[Freshness and durable writes](foreground-016.md) ·
[Answers and citations](retrieval-016.md) ·
[Public rankings](public-016.md)

## Which code ran

| Local revision | Purpose |
| --- | --- |
| `dda0bc08efd5b9627a820177cd05989bdc81c450` | Tallyho 0.15 reference |
| `4aaa20992c58e2d0f5367d8e56aa16e94460bb0d` | [Fictional questions and judgments](retrieval-016-plan.md) |
| `9725ffe6171f2cd3b1036166316121208f380747` | Frozen 0.16 candidate; first stress run and native score comparison |
| `67ba77aa7758140d8c2fdfec10ebb48791e13293` | [Candidate, settings and scoring rules](retrieval-016-candidate.md) before either engine saw the questions |
| `4b5a00d50cdddef09d153d71f0d730fe02bd7469` | Corrected support checks; maintenance, foreground and first paired contention runs |
| `d57ba4c17a18b3393676861c8bd644a80f984e56` | Stricter input checks on the two new benchmark drivers |
| `cc5cedf745fb01ba18b84142b9d71ba3f648ec70` | Final reader: bound temporary vectors and stop older directory decodes on failure |
| `abfb4881f32e0e752608ce3e56af5bb76a9ceb45` | Blood fast-resume reference |
| `3dafec8ba1953c3024d385731e2b120efbb02d5f` | Blood fast-resume with earlier picker output, tested with the frozen engine |
| `308b887b840e0d878d92e286c847031057d9a279` | Test cleanup for failed picker launches, used with the corrected engine |
| `62648fb98a708d2a09fb3cd1bd423b6769701deb` | Tests for refresh during filter edits, used with the final reader |
| `976f8dc41e52a8a1efeee9d4d8e3625a85a7bb14` | Test scripts only: explicit worker settings and cleanup on CLI timeouts |

Both applications share the [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25)
pin through [Tallyho's package set](../../pkgs.nix) and
[grisetio/blood-nix](https://github.com/grisetio/blood-nix/commit/1184c3845963ff726629aad6be5c1450281bcdb1).
The pin and nixpkgs revision are unchanged from 0.15. An offline
Linux VM ran that compiler. The Linux host used Blood 0.0.23 for
comparisons with earlier studies. Compare versions within each
environment: scheduling and storage differed too.

We checked the compiler archive and binary digests, kept each
compiler with its sealed standard library and matching package
sources, and verified the files staged for each final build against
the recorded revisions. We ran the compiler and linker directly.
The separate Nix checks below evaluated recipes. No upstream
attestation was available to verify that the published compiler was
built from the tagged source.

## Tests and checks

The test selections overlap. `Workspace` covers the engine, benchmarks
and local regex and verify packages. The CLI has separate integration
checks. `Release` selects the engine and benchmark tests with
optimizations enabled. Both suites ran with four workers and verdict
caching disabled. `blood check` passed. The last column counts
advisories from `blood lint`.

| System, Blood | Engine | Workspace | Release | Lint |
| --- | --- | ---: | ---: | ---: |
| Host, 0.0.23 | `9725ffe` | 2,432 | 1,723 | 23 |
| VM, 0.0.25 | `9725ffe` | 2,465 | 1,723 | 23 |
| Host, 0.0.23 | `4b5a00d` | 2,439 | 1,730 | 22 |
| VM, 0.0.25 | `4b5a00d` | 2,472 | 1,730 | 22 |
| Host, 0.0.23 | `cc5cedf` | 2,440 | 1,731 | 22 |
| VM, 0.0.25 | `cc5cedf` | 2,473 | 1,731 | 22 |

The final advisory count matches [0.15](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/validation-015.md#which-code-ran).
Nine findings concern public APIs with multiple boolean parameters.
The [test data](validation-016.json) list counts by category.

The final focused release suite passed 71 tests with one worker and
again with eight. The multiworker runs required the
[parallel paths](../../tallyho/search/parallel_query_tests.blood)
to dispatch. The final host also passed 21 resource and concurrency
checks at each of one, two, four, eight and twelve workers. Five
optional release tests covered [hard limits](../../tests/hard_cap_tests.blood),
[semantic search](../../tests/semantic_tests.blood) and
[graph refresh, receipts and corruption](../../tests/ann_parallel_tests.blood).

- **Published examples.** One extra test put eight examples together
  in development with one worker and in release with four. It covered
  [in-memory search](../../README.md#embed-the-library),
  [disk search and lookup](../contracts.md),
  [automatic and scoped refresh](../indexing/live-readers.md),
  [projected opens](../storage/packed.md#decode-projected-segments-in-parallel)
  and [concurrent publication](../indexing/writer.md#read-while-a-commit-runs).
- **Benchmark inputs.** The [allocation driver](../../tests/allocations.blood)
  passed three release tests and the [contention driver](../../tests/contention.blood)
  passed nine. We checked malformed JSON, misplaced query keys, input
  and output failures. Valid requests against missing paths and
  empty directories returned status 1 and created no files. A malformed
  second query failed before a write, with empty stdout and `CURRENT`
  unchanged. The [key check](../../tests/query_input.blood) applies
  directly inside each benchmark query. Unknown fields in a
  general-purpose `Query` still follow the ordinary decoder's rules.
- **CLI.** Both environments passed [280 oracle pages](../../tests/oracle.py),
  [140 search/top pairs](../../tests/expressions.py),
  [command-line checks](../../tests/cli_tools.py) and
  [recovery](../../tests/recovery.py).
- **Blood fast-resume.** Both environments passed 76 tests each in
  development, release and single-worker release, with no lint findings.
  Nine integration checks used only synthetic data. They covered all
  14 adapters, persistence, malformed and incomplete inputs, databases,
  artwork, preview, command selection and refresh during input. The
  identifier comparison kept 43 of 51 targets first (MRR 0.915).
  The picker used Tallyho as its only search engine, without a model
  or inference service.
- **Picker replay.** The original progressive test dropped the worker
  setting when it created a clean child environment. We fixed the
  test and repeated it against the same binary on each system with
  `BLOOD_THREADS` unset, 1 and 4. We checked the setting on all 79
  direct launches per run. These checks cover what the harness passed
  to the process. They do not measure how many workers ran. Two forced
  picker failures and one preview failure per system also confirmed
  cleanup of blocked refresh children.

### Publication and recovery

On the Linux host, three writers replaced, deleted and reinserted
overlapping parcel IDs while two readers and a compactor ran. The
[stress test](../testing/stress.md) reconstructed each snapshot from the
actual publication order. The seed fixes the generated requests.
The final live count also depends on the order of writes. The
unseeded control used rotating replacements.

| Engine | Seed | Rounds | Batches | Reads | Compactions | Live | Last generation |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `9725ffe` | 1601 | 1,000 | 24,000 | 16,000 | 1,001 | 523 | 25,002 |
| `9725ffe` | unseeded | 50 | 1,200 | 800 | 51 | 1,060 | 1,252 |
| `4b5a00d` | 1602 | 100 | 2,400 | 1,600 | 101 | 417 | 2,502 |
| `cc5cedf` | 1603 | 100 | 2,400 | 1,600 | 101 | 486 | 2,502 |

Each run forced twelve exits: ten during publication and small-commit
tests, plus two during compaction of an edited ordered index. We also
tested record repair and deliberate damage to manifests, directories,
postings, stored records and transducers.
The kernel stayed up. These checks cannot establish behavior after
power loss. The [write tests](foreground-016.md) also measured syncs,
reader progress, stale views, maintenance and full compaction.

### Scoring and retrieval

- Six exhaustive replays, one per engine revision and environment
  in the test table, matched the 0.15 score streams. Each covered
  552 ranked lists, 782,258,218 matches, 352 offset requests and
  64 additional weighted lists. The [native comparison](parity-016.md#complete-rankings)
  found strict pair reversals even though canonical top-20 IDs agreed.
  Separately, we [rescored the timed pages](parity-016.md#returned-pages)
  under each engine's own scoring settings. Every difference in
  membership was at a tie. The 10,000-hit control found strict
  reversals below those pages. Switching to
  [physical statistics and single precision](parity-016.md#scoring-options-at-10000-hits)
  brought the count from 1,306 to zero against counted Tantivy
  and from 1,314 to two against its top-only collector.
  The locked Tantivy 0.26.2 comparator passed 13 tests.
- The host passed all 27 optional [Python comparisons](../testing/conformance.md),
  including [expected JSON differences](../testing/json-conformance.md#differences-checked-separately).
  We also matched 243 native JSON phrase scores and frequencies.
  In eight supplemental similarity runs each on the corrected and
  final readers, Tallyho gave one output fingerprint. The binding
  produced two reference streams for the second generation, both
  within the test tolerance.
- For the [fictional study](retrieval-016.md) we checked all 126
  reports on each compiler: 21 configurations across four note scopes
  and two conversation lengths. Scores, order, decisions and citation
  checks agreed after removing timing fields and false `support`
  markers. The two later builds each replayed all 72 candidate reports
  per compiler. They matched one another. Against the frozen candidate,
  one note decision changed in all three `Support` runs. The primary
  comparison met the citation criterion and missed the answer criterion.
- The [public study](public-016.md) covers 5,200 queries in eight
  exports on the host. All 36 historical ranking fingerprints and
  48 controls across builds matched. We kept results after the freeze
  separate. The final reader reproduced the corrected build for all
  16 lexical and LSA `Support` reports, including the answer decisions.
  Against the frozen candidate, 117 decisions changed and one
  evidence ranking switched its first two hits. None of the three
  public relevance metrics changed.

## Linux and macOS

The Linux builds used generic CPU targets, static musl,
`--release --opt 3` and LTO off. We checked the ELF architecture and
verified that each binary had no dynamic loader, shared dependencies,
runtime search path or embedded Nix store path.

| Static file (bytes) | Host x86-64 | VM x86-64 | VM ARM64 |
| --- | ---: | ---: | ---: |
| Tallyho CLI | 6,314,584 | 6,269,536 | 5,199,912 |
| Benchmark | 5,615,256 | 5,643,040 | 4,650,304 |
| Blood fast-resume | 10,324,552 | 10,545,104 | 8,936,696 |

We used QEMU 11.1.2 with `cortex-a53` for ARM64. These are execution
and compatibility checks. We have no physical ARM measurements.

- The [exchange test](../../tests/cross_platform.py) ran in both
  directions between 0.15 and 0.16 on x86-64, then between the
  final x86-64 and ARM64 builds. It covered text, typed fields,
  mapped columns, vectors, compressed commits, passages and graph
  operations. The test allows small floating-point differences.
- We compared exact ordered hits and scores from the host x86-64
  build and the ARM64 build running under QEMU in the VM. On clean
  and edited copies of all three workloads, each returned 272
  collector pages over 544 timed calls. All pages matched the
  [0.15 page hashes](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json). Both builds also reproduced
  12 lexical reports: `Auto` and `Support` on all six fictional inputs.
- We alternated x86-64 and ARM64 fast-resume writers on 512 synthetic
  sessions, once starting on each architecture. Four edits and a
  deletion changed the keyword count from 52 to 55. Restoring two
  originals kept it at 55. Full, keyword and empty listings matched
  clean rebuilds. The first test script expected the 100,000-session
  cache format. We reproduced the 512-session layout on the host and
  checked its [manifest flags](../storage/format.md) (`0x14000203`), CRC
  and external segments separately. All three stages also matched
  the host 0.15/0.16 exchange. The emulator needed a library search
  path in the VM. We passed it to QEMU and used `-U LD_LIBRARY_PATH`
  to keep it out of the application's environment. Under `qemu64`,
  CLI help and the app's version output matched native execution.

The [Nix target helper](../../nix/target.nix) produced 36 commands:
two applications, three build hosts (x86-64 Linux, ARM64 Linux,
Apple Silicon macOS), two same-OS target architectures and three
optimization levels (`3`, `s`, `z`). We evaluated eight benchmark
configurations and checked the allocation driver against the old
library. Pinned nixpkgs rejects an Intel Mac build host. Size
optimizations were checked at command generation only.

On Linux we exported LLVM IR for each Mac target with
`blood build --release --emit ir`. We verified every module's size
and digest against the manifest. Clang 21.1.8 compiled the modules
with `-O3`. LLD linked diagnostic libraries with unresolved imports
allowed. Intel used full LTO. We checked the Mach-O headers for
architecture, library type and macOS 15.0 deployment version.
Each target's list of unresolved imports matched its 0.15 list.

| Program | Target | LTO | Modules | IR bytes | Unresolved imports |
| --- | --- | --- | ---: | ---: | ---: |
| Tallyho CLI | ARM64 | off | 211 | 136,933,387 | 91 |
| Tallyho CLI | Intel | full | 211 | 135,294,849 | 92 |
| Blood fast-resume | ARM64 | off | 278 | 248,357,248 | 132 |
| Blood fast-resume | Intel | full | 278 | 244,554,249 | 133 |

**Neither Mac executable was linked against Apple's SDK or run on macOS.**

## Reproduce

Use the [workspace recipe](methods/search.md#prepare-the-workspace) in
a disposable copy. Use the [pinned compiler](../../nix/blood.nix)
for the VM checks. To repeat the host controls with
[Blood 0.0.23](https://github.com/grisetio/blood-nix/commit/2fc168fc7611d011ecacc20c7e6a6d3ed063c89d),
replace only `nix/blood.nix` in each disposable copy with the file
from Tallyho `9370287f268723f5e12c0dacc5030b76aecc0f81` before
evaluating `pkgs.nix`. That selects the matching compiler, sealed
standard library and package sources. See the [static build recipes](../compatibility.md#build-targets)
for the native and ARM64 CLIs. Keep the compiler cache outside the tree.
The commands below use the original flat source layout at the
[measured revisions](#which-code-ran). In the current checkout, use
[package or directory selection](../README.md#development-and-testing)
instead of the flat glob and file list.

```bash
set -euo pipefail
export BLOOD_NO_VERDICT_CACHE=1 BLOOD_THREADS=4 BLOOD_JOBS=6
export BLOOD_TEST_TIMEOUT_MS=200000
TALLYHO_REQUIRE_PARALLEL=1 blood test
TALLYHO_REQUIRE_PARALLEL=1 blood test --release tallyho/*_tests.blood bench/*_tests.blood
blood check tallyho cli bench
blood lint tallyho cli bench
focus=(tallyho/{auto_refresh,base_lengths,open_parallel,parallel_query}_tests.blood
       tallyho/{ordered_boundaries,ordered_sparse,ordered_table_bound,cancel_collectors}_tests.blood
       tallyho/{concurrent_commit,concurrent_reload,try_reload,support,reply_support}_tests.blood
       bench/{main,recall_type,passages}_tests.blood)
BLOOD_THREADS=1 blood test --release "${focus[@]}"
BLOOD_THREADS=8 TALLYHO_REQUIRE_PARALLEL=1 blood test --release "${focus[@]}"
```

Use a second copy for the [optional tests](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/validation-014.md#repeating-the-checks).
For the integration checks set `th`, `old` and `arm` to the absolute
paths of the final native, reference native and final ARM64 executables.
Use a Linux x86-64 host with a local filesystem for this example:

```bash
set -euo pipefail
export BLOOD_THREADS=4
for test in oracle expressions recovery cli_tools; do
  python3 -ISB "tests/$test.py" "$th"
done
python3 -ISB tests/cross_platform.py "$old" "$th"
QEMU_CPU=cortex-a53 python3 -ISB tests/cross_platform.py "$th" "$arm" \
  --emulator qemu-aarch64
python3 -ISB tests/stress.py "$th" --rounds 100 --seed 1603
```

For the 1,000-round stress run use the frozen build and seed 1601.
For the ARM64 benchmark use the [parity requests](parity-016.md#reproduce)
and one repeat per collector. Use `wide` for tickets and 2M, `first33`
for 10M. Run serial with one worker, parallel with four, then top-first
parallel with eight and top-first cached with four. Compare compact
sorted-key JSON for both hit arrays with `checks` in [parity-015.json](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/parity-015.json).
For the [lexical inputs](retrieval-016.md#reproduce) use four workers.
Remove the fields described under `method.legend.canonical` in
[retrieval-016.json](retrieval-016.json) before comparing reports.
