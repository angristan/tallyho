# Tallyho 0.14 validation

> Consumer checks used a separate, unpublished fast-resume branch.
> The Tallyho builds and tests run independently of that application.

The updated engine reads the same files as 0.13. We exchanged indexes
in both directions with 0.13 on Linux, and between x86-64 and ARM64
builds of 0.14. Recompile embedded callers and check the
[API changes](../compatibility.md#compatibility-and-upgrades) before
depending on a new option. The tests used local synthetic data and
public retrieval collections.

[Builds and checks](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-014.json) ·
[Answer selection](retrieval-014.md) · [Public results](public-014.md) ·
[ANN opening](ann-014.md) · [Tantivy comparison](parity-014.md)

## Which code ran

The final engine was `0844e1943829b4dea767409246e84922ad55cbaa`.
The baseline was `13a6a3186fe4f81411dcbeeca5042f897ab67de8`.
Each timing series used the same compiler for both engines. The host
series used Blood 0.0.23 to reproduce the earlier measurements. We
tested the pinned [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24)
and matching packages from [blood-nix v0.5.0](../../nix/blood.nix)
in an offline Linux VM. We staged the sources and ran the build
commands directly. Release executables used a generic CPU target,
optimization level 3, static musl and LTO off.

- **Engine.** 2,403 workspace tests and 1,661 optimized engine
  and benchmark tests passed. These suites overlap. We disabled verdict
  caching. Check passed. Lint reported 22 advisories, all in files
  unchanged from 0.13.
  The separate update driver passed four tests. Five more optimized
  tests covered [local LSA](../../tests/semantic_tests.blood),
  [limits](../../tests/hard_cap_tests.blood) and a [40,000-vector graph](../../tests/ann_parallel_tests.blood)
  with refresh, an outdated receipt, resave and corruption.
- **CLI.** The native build passed [280 oracle pages](../../tests/oracle.py),
  [140 expression search/top pairs](../../tests/expressions.py),
  [CLI integration](../../tests/cli_tools.py), [recovery](../../tests/recovery.py)
  and [migration](../../tests/migration.py).
- **Reference.** All 27 optional [Tantivy comparisons](../conformance.md)
  passed with the 0.26.2 Python binding. They include checks for two
  [expected JSON differences](../json-conformance.md#differences-checked-separately):
  numeric ranges and path existence. The locked
  [native comparator](../../tests/native-tantivy/README.md) passed 13 tests.
  Its [JSON phrase probe](../../tests/native_json_slop.py) matched
  243 scores and frequencies over 45 phrases and two predicates.
  These checks cover selected behavior; [measured ranking differences](parity-014.md#complete-rankings)
  remain.
- **Recovery.** The [500-round stress run](../stress.md) completed
  12,000 batches from three writers, 8,000 concurrent reads and 501
  compactions. All 1,060 live rows matched at generation 12,502.
  Ten forced process exits and five corruption cases passed. The kernel
  stayed up. This exercise cannot predict power-loss recovery or the
  [longest durable commit times](performance-013.md#write-latency).
  The compression and sync protocol are unchanged.
- **Consumer.** The Blood fast-resume revision
  `41350fd0f7101a1bb9d487d9ff6d6609202c3229` passed 72 tests in each
  of development and release mode, plus a one-worker replay of nine
  refresh tests. Checks covered the demo, artwork, 14 adapters, persistence,
  transcript and database integrity, the picker, preview, progressive
  refresh and identifier searches. The application uses Tallyho alone
  for search and needs no model. All histories were synthetic.

## What changed after the retrieval freezes

The [confirmation](retrieval-014-follow-up.md) fixed the comparison at
`34741d2`. We subsequently changed the [ordered collector](../../tallyho/ordered_search.blood)
and [position dictionaries](../../tallyho/ordered_table.blood) in
`23036d2`. Independent review also found three cases in the proposed
answer checks. We corrected them in `0844e19`:

- A reply such as “Currently confirmed.” can repeat the question's
  intent without naming its subject. The [term check](../../tallyho/answer.blood)
  now excludes those cues from topical support.
- A word such as “replacement” can also name the object being measured.
  Its presence still counts for identifying the measurement subject.
- [Duration checks](../../tallyho/quantity_tests.blood) recognize units
  such as `5hrs` and `5heures`. They still reject clock times such as
  `5h30` for a duration.

We repeated the follow-up comparison on both sets, with both compilers.
We compared each query after dropping timing fields, including answers,
citation order and scores. All 2,560 note pages and 64,512 conversation
pages agreed across compilers and with the follow-up build. The 128
reports include 0.13 controls. One note page means one question in one
run. A conversation page means one question, retrieval method and layout at
one length. With the original clauses, pretrained `Auto` matched 0.13
on all 256 note questions and 7,168 conversation pages. This replay
adds no independent judgments and leaves the first study's losses in
the [original results](retrieval-014.md).

The [public study](public-014.md) used the complete exports for each
frozen build. We checked the final code against the second freeze on
all **3,995 exported queries**, each in five runs. This includes
NFCorpus development. Each run used every document in its collection.

- Blood 0.0.24 in the VM covered 11,116 query records. This includes
  every lexical run, all five runs on SciFact and both NFCorpus splits,
  and 32 queries in each vector run on FiQA, SciDocs and ArguAna.
  On those three collections we took positions
  `floor(i * (n - 1) / 31)` in zero-based input order for `i = 0..31`.
- Blood 0.0.23 on the host covered the other 8,859 records. We split
  the remaining queries into contiguous groups in input order. For
  the sketch, use eight groups for FiQA, six for SciDocs and four for
  ArguAna. For each of the two LSA runs, use two groups for ArguAna
  and one for the other collections. Refit on the same documents in
  every group. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-014.json) give the input hashes
  in `public_complement`.

We joined the two disjoint runs by query ID and restored export order.
Across the 19,975 records, `public_complete` compares each query
with the follow-up after dropping timings. All rankings, scores and
answer decisions matched. The public judgments measure document
relevance. They cannot tell us whether an answer should have been shown.

## Linux and macOS

| Static Linux executable | x86-64 bytes | ARM64 bytes |
| --- | ---: | ---: |
| `th` | 6,191,008 | 5,125,480 |
| Blood fast-resume | 10,491,376 | 8,891,384 |

The ELF checks found the expected architectures, no interpreter,
dynamic dependencies, runtime library paths or embedded Nix store
paths. Help matched under QEMU 11.1.2 on `qemu64` and `cortex-a53`;
the ARM64 demo also matched native x86-64. The
[cross-platform tests](../../tests/cross_platform.py) exchanged
snapshots, vectors, passage catalogs and ANN files. New cases cover
French questions with scoped counts, repeated dense terms, subnormal
boosts and the distinction between an absent row and a zero score.
A separate ARM64 probe ran the ordered block decoder's private test.
These are little-endian checks. We have no physical ARM timings.

We also ran the two Linux CLIs on a copy of the
[51,000-vector graph](ann-014.md). Its 22 MiB sidecar takes the
parallel path with four workers. We replayed query 0 without filters,
query 1 with 10% of buckets and query 2 with 1%, using the
[scale driver's inputs](../../bench/ann_scale.blood). All three top-ten
lists matched exhaustive search. The CLI responses matched byte for
byte with one and four workers and with the serial 0.13 reader.
Both current builds saved identical graph bytes. All three readers
rejected a flipped bit in the trailer.

For fast-resume, the two Linux builds took turns refreshing a cache
with 1,031 synthetic Codex sessions. With 64 edits, one torn file and
one missing file, both retained the old records for the last two and
applied the edits. After repair both removed the missing record.
At each step both builds and the previous x86-64 app on Tallyho 0.13
returned identical JSON for the full listing and a text search.

The matched 0.13 exchange used the common CLI operations only, including
compressed commits and packed cosines. We built the format 1 and 2
readers with 0.0.24. Its ownership checks rejected seven intermediate
readers, from the pre-extension build through 0.11. We used unmodified
0.0.23 builds for those checks. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-014.json) identify
the revisions and binaries.

For both commands, we [evaluated the target recipe](../../nix/target.nix)
on each Linux host architecture and Apple Silicon macOS, with both
same-OS target architectures and `opt=3`, `s` and `z`: 36 evaluations.
Pinned nixpkgs rejects an Intel Mac build host. Evaluation only checks
how the build command is constructed.

On Linux we also exported LLVM IR for both Mac targets with Blood
0.0.24. We checked every module length and digest against the export
manifest, then compiled with Clang 21.1.8 at `-O3` and linked diagnostic
Mach-O libraries with LLD, using full LTO for Intel. We checked the
architecture and macOS 15.0 deployment target in the headers.

| Entry | Target | Modules | Unresolved imports |
| --- | --- | ---: | ---: |
| `th.main` | aarch64 | 217 | 91 |
| `th.main` | x86_64 | 217 | 92 |
| `fr.main` | aarch64 | 277 | 132 |
| `fr.main` | x86_64 | 277 | 133 |

The diagnostic links allowed unresolved imports. **Linking a complete
executable against the Apple SDK and running it on a Mac remain untested.**

## Repeating the checks

Use a disposable source tree and [prepare the workspace](../benchmark.md#prepare-the-workspace)
with matching library sources. Keep the compiler cache outside that tree.
Run the normal suites first:

```bash
set -euo pipefail
export BLOOD_NO_VERDICT_CACHE=1 BLOOD_THREADS=4 BLOOD_JOBS=4
export BLOOD_TEST_TIMEOUT_MS=200000
blood test
blood check tallyho cli bench
blood lint tallyho cli bench
blood test --release tallyho/*_tests.blood bench/*_tests.blood
```

Run the following in a **second disposable copy** of the prepared
workspace. These optional tests need release builds and enough memory
for several large indexes. Discard that copy afterwards. The default
Nix build runs every test file under `tallyho/` and `bench/` in
development mode.

```bash
set -euo pipefail
export BLOOD_NO_VERDICT_CACHE=1 BLOOD_THREADS=4 BLOOD_JOBS=4
export BLOOD_TEST_TIMEOUT_MS=200000
cp tests/{semantic_tests,hard_cap_tests}.blood tallyho/
cp tests/ann_parallel_tests.blood bench/
blood test --release tallyho/semantic_tests.blood
blood test --release bench/ann_parallel_tests.blood
blood test --release --timeout 360 tallyho/hard_cap_tests.blood
```

For the static executables use the [target recipes](../compatibility.md)
and [optional drivers](../benchmark.md#prepare-the-workspace) in a clean
tree. Set `th` to the absolute path of the native executable.
With the trusted Python binding directory in `TANTIVY_PATH`:

```bash
set -euo pipefail
for test in oracle expressions recovery cli_tools; do
  python3 -ISB "tests/$test.py" "$th"
done
for test in tests/*conformance.py tests/aggregation_compatibility.py; do
  python3 -ISB "$test" "$th" --binding "$TANTIVY_PATH"
done
python3 -ISB tests/stress.py "$th" --rounds 500
```

### Historical readers

The [general migration recipe](../compatibility.md#reproduce-the-migration-checks)
uses each revision's own Nix dependencies. To repeat **this** comparison,
use `historical_readers` in the [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-014.json) for the nine
source revisions, compiler versions and executable hashes. For each
reader, unpack `workspace.blood`, `tallyho/`, `cli/` and `bench/` from
that revision into a new directory. Copy `pkg/regex` and `pkg/verify`
from the matching compiler sources. Use Blood 0.0.24 for `v1` and `v2`
and [0.0.23 via blood-nix v0.4.1](https://github.com/grisetio/blood-nix/tree/2fc168fc7611d011ecacc20c7e6a6d3ed063c89d)
for the other seven. Leave the historical source unchanged.

Use the [Linux target helper](../../nix/target.nix) for the compiler
wrapper and musl sysroot. With `BLOOD_CPU=generic`, build each reader
with `blood build --release --opt 3 --lto off --target x86_64-unknown-linux-musl th.main -o "$old/$name"`.
Here `old` is an absolute directory outside the sources and `name` is
the reader's key. Return to the current source tree and set `arm` to
the path of the ARM64 executable for the [QEMU exchange](../compatibility.md#supported-environment):

```bash
set -euo pipefail
export BLOOD_THREADS=3
python3 -ISB tests/migration.py "$old/v1" "$old/v2" "$th" \
  --previous "$old/previous" --ordered "$old/ordered"
QEMU_CPU=cortex-a53 python3 -ISB tests/cross_platform.py "$th" "$arm" \
  --emulator qemu-aarch64 --previous "$old/v06" --previous-07 "$old/v07" \
  --previous-09 "$old/v09" --previous-010 "$old/v010" --previous-011 "$old/v011"
```

### Arithmetic and local embeddings

To repeat the arithmetic probe, call
the private `idf_log` from within `tallyho` in a temporary build. Write
each result's binary32 bits in little-endian order for all 8,388,608
inputs in `[1, 2)`, then every 128th mantissa starting at zero for each
unbiased exponent from 1 through 64, then 2⁶⁵. All 12,582,913
values matched the x86-64 glibc 2.44 `logf` result bit for bit on both
Linux targets under each compiler. This sample leaves other inputs
and other math libraries untested.
The same probe fit a default [sketch](../lsa.md#try-a-lexical-sketch)
on eight strings and compared the model ID and five concatenated I8
fields. The inputs and fingerprints are in `arithmetic` in the
[check results](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/validation-014.json).
