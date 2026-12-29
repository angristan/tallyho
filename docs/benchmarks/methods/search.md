# Persistent search benchmark

Compare how Tallyho and Tantivy open and search their own indexes
built from the same input. See [0.16 timings and complete rankings](../parity-016.md)
and [reader freshness under writes](../foreground-016.md).
For nested exact, fuzzy and path queries, use the
[session search benchmark](../../search/nested-execution.md#reproduce-the-session-search-benchmark).
The [benchmark index](../README.md) lists the other drivers and
[earlier reports](../README.md#historical-measurements).

The [driver](../../../tests/tantivy.py) needs Linux, release builds of `th` and
`bench-th`, Python 3.14 and either the [native Rust comparator](../../../tests/native-tantivy/README.md)
or the official Tantivy Python binding. Use a
writable temporary directory with space for the batch and both indexes.

## Prepare the workspace

On Linux, use [bench.nix](../../../bench.nix) to build the optional benchmark
twice with the same compiler, generic CPU target and release optimization
`3`. The host build uses glibc. The static build uses the same musl
toolchain as the CLI. To compare a different checkout with these settings,
pass `--arg src /absolute/path/to/checkout`.
If a Nix derivation produces `src`, its lock file must match the packages
cached by the current checkout. Pass a local path to build the cache from
another checkout’s own lock file.

```sh
bench=$(nix-build --no-out-link bench.nix)
"$bench/bin/bench-th" --recent 100000 31 > recent.json
"$bench/bin/bench-static" --recent 100000 31 > recent-static.json
```

For the optional [update replay and score checks](../../../tests/native-tantivy/README.md#check-every-matching-score),
pass `--argstr driver updates`, `changes`, `foreground`, `contention` or `ranked`
to `bench.nix`.
Each produces a host executable and a `-static` variant in `bin/`.
With `--arg src`, the driver comes from this checkout and the engine
comes from the selected source tree. Use an engine that supports the
driver's APIs. The current `ranked` and `contention` drivers require
Tallyho 0.16. `foreground` requires at least 0.15.
Use [the contention driver](contention.md) to compare polling and
queued refresh while two writers commit batches to the same index.
The [independent ANN reference](ann.md#check-churn-at-capacity-and-bulk-deletions)
uses `--argstr driver ann_exact`.

### Measure allocations

Pass `--argstr driver allocations` to `bench.nix`.
Give the [allocation driver](../../../tests/allocations.blood) a JSON
object with one `query` field on standard input (up to 1 MiB).
It rejects the regular benchmark's `queries` and `repeats` fields
and [unknown keys](../../../tests/query_input.blood) directly inside `query`.
An empty `query` object requests all documents. Put `field`, `kind`
and `text` inside a clause as shown below.
Use the same relative index path for both revisions: directory names
can affect allocation sizes. Start a fresh process for each collector.

```sh
out=$(nix-build --no-out-link bench.nix --argstr driver allocations)
request='{"query":{"limit":33,"tantivy_norms":true,"clauses":[{"field":"body","kind":"term","text":"w0"}]}}'
for mode in exact top_k; do
  printf '%s\n' "$request" | BLOOD_THREADS=1 "$out/bin/allocations-static" index "$mode"
done
```

`opened`, `first` and `repeated` give allocation counts and cumulative
heap bytes charged by Blood on the calling thread during `open_index`,
the first query and three more calls on the same reader. The byte counts
include allocator rounding and reuse of blocks. Input parsing, JSON
output and closing the index fall outside the counters. The driver
checks the IDs and score bits on every repeat, plus the total in
`exact` mode. It uses serial APIs because each worker has separate
counters. Mapped files and peak resident memory need separate measurements.

### Run Blood directly

Start in a clean disposable copy of the source tree. For checkouts without
`package.lock`, including the measured 0.15 and 0.16 revisions, use the
[earlier workspace recipe](https://github.com/angristan/tallyho/blob/2dc5b3117bcb80c8640f03740f01e25972b1281f/docs/benchmarks/methods/search.md#run-blood-directly).

The commands below use the [pinned compiler](../../../pkgs.nix) and a
private copy of the [locked package cache](../../../nix/deps.nix). Run
[focused tests](../../README.md#development-and-testing) or other Blood
commands inside the parentheses, in place of the two `blood build` lines.
The subshell removes its cache on exit.

```sh
compiler=$(nix-build --no-out-link -E '(import ./pkgs.nix).blood')
deps=$(nix-build nix/deps.nix --no-out-link)
python=$(nix-build --no-out-link -E '(import ./pkgs.nix).python3')
export PATH="$compiler/bin:$python/bin:$PATH"
export BLOOD_CALLS=off BLOOD_DIRECT_LD=0 BLOOD_OFFLINE=1 BLOOD_TOOLCHAIN=local BLOOD_DAEMON=0
export BLOOD_CPU=generic BLOOD_LTO=off
(
set -eu
BLOOD_CACHE_DIR=$(mktemp -d)
export BLOOD_CACHE_DIR TMPDIR="$BLOOD_CACHE_DIR" BLOOD_PKG_CACHE="$BLOOD_CACHE_DIR/packages"
trap 'rm -rf -- "$BLOOD_CACHE_DIR"' EXIT
blood --version
cp -R "$deps" "$BLOOD_PKG_CACHE"
chmod -R u+w "$BLOOD_PKG_CACHE"
blood --frozen pkg fetch --offline
blood build --release --opt 3 th.main -o ./th
blood build --release --opt 3 measure.main -o ./bench-th
)
```

### Compare against tantivy-py

The reference binding is a separate input. The project's nixpkgs
revision supplies Tantivy 0.27.0; the comparisons here used **0.26.2**.
Set `TANTIVY_PATH` to the trusted `site-packages` directory for that
version. The x86-64 Linux reference used this signed Nix store artifact:

```sh
export TANTIVY_PATH=/nix/store/ayc04c2173k4bw7148g582j5d69czg41-python3.14-tantivy-0.26.2/lib/python3.14/site-packages
```

The SHA-256 of `tantivy/tantivy.cpython-314-x86_64-linux-gnu.so` there is
`1788898d3f90c89ab5d3d00b09d90ecbcc7bcede77efc72c9db7ca84a63c3ef7`.
Use an isolated environment with synthetic data. From the prepared workspace:

```sh
python3 -ISB tests/tantivy.py ./th ./bench-th --binding "$TANTIVY_PATH" \
  --short 10000 --long 2000 --limit 20 --repeats 101 > report.json
```

For a smoke test, use `--short 300 --long 300 --repeats 3`. For a larger
short-record run, use `--short 100000`. Keep each batch below the CLI's
256 MiB input limit. `-ISB` isolates Python from the script directory, user
packages and `PYTHONPATH`. Only the Tantivy workers add the trusted binding
directory to `sys.path`, so `tests/tantivy.py` cannot shadow the package.

## In-memory search

Run `./bench-th` for the [single-segment workload](../../../bench/main.blood)
with 10,000 documents. You can pass one count from 100 to 100,000, as in
`./bench-th 100000`. The driver exits with status 2 before timing if the
count is invalid or you pass extra arguments.

Each document has a two-word title and
a four-word body with a distinct `componentN` token. Every tenth title
contains `migration`; the others contain `release`.

For each of seven queries, the driver runs one warm-up and 101 timed
searches with a limit of 100. It checks the total, IDs and score bits on
every repeat. Timing includes planning and collecting the page. It
excludes parsing, building the index and printing results. See the [original
measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/performance.md) for the timing method and its limits.

## Native Rust and larger runs

Build the [two Rust probes](../../../tests/native-tantivy/README.md) separately.
They are optional test dependencies. Neither the engine nor `th` links
against Tantivy. To measure a 2-million-document corpus in bounded batches:

```sh
python3 -ISB tests/tantivy.py ./th ./bench-th \
  --native ./tests/native-tantivy/target/release/native-tantivy \
  --short 2000000 --long 2000 --limit 20 --repeats 11 --tantivy-norms \
  --batch-size 50000 --gets 512 --reader-profiles 5 --compact > large.json
```

With `--batch-size` both writers commit every batch. Keep each serialized
batch below 32 MiB. The generator writes a temporary file and keeps one byte
per document per query for membership checks. The output includes each
writer's receipt and Linux peak RSS for individual child processes.
`--gets` compares random and sequential retrieval against native Tantivy.
The driver checks count, body bytes and CRC32 over each sequence.
`--compact` measures Tallyho's rewrite and verification separately, then
checks the exact and top-k pages against the pre-compaction results. It
doesn't request a forced Tantivy merge.

`--reader-profiles N` launches N extra fresh processes per engine for
each of four cases: open only, rare term, dense OR, and dense phrase. Each
nonempty request runs both collectors twice and must reproduce the original
pages. `engines.*.reader_profiles` records each child's opening time, wall
time, CPU, peak RSS and minor and major page faults. File-backed pages
contribute to RSS. These runs follow the main measurement with a warm OS
cache. Each sample covers the full process lifetime, including startup.

If exact top-k ID sets differ, `cutoff_audit` records how many IDs appeared
in only one set. Each engine scores the union again outside the timers.
`all_tied` means every differing ID scored exactly at the last returned
score **in each engine**. Scores from the two engines can differ slightly.
The audit checks the returned pages; it cannot detect a better result
omitted by both engines.

## What the driver checks

Each writer reads the same JSON batch in the same order. Documents have a
stable ID and one stored, searchable `body`. Short bodies start with 12–36
words and long bodies with 512–1,536. The generator samples 16,384 tokens
with weights proportional to rank raised to −1.12, then adds markers for
rare terms, phrases and typos. Lowercase ASCII letters and digits separated
by spaces give both default analyzers the same token boundaries. This
workload does not exercise Unicode normalization, stemming or synonyms.

The driver scans each generated body for expected IDs. It tests rare and
dense terms, optional-term unions, adjacent phrases, a miss and the fuzzy
prefix `migart` (one transposition from `migrat`). Only `migration` and
`migratory` match that prefix in this vocabulary.

The first two runs use 256 documents per profile and request every hit from
both collectors. Each result must contain precisely the expected IDs. Each
control makes a first call and one warm repetition per query and collector.
Exclude the controls from latency comparisons. The next two runs check
exact totals, page lengths, unique matching IDs and descending finite
scores. Tallyho's two collectors must
agree on the ranked page. Across engines the report shows exact-page ID
overlap, strict pair reversals among shared IDs (ties excluded) and maximum
absolute score difference. Ties at the cutoff can change membership. Field
length encoding and scoring can also change rank.

## Reading the JSON

- `runs[].engines` records logical file bytes, segment counts, one fresh
  process open time, separate writer and reader wall times, user and
  system CPU seconds and Linux
  `wait4` peak RSS in KiB. A fresh, small launcher starts each process
  so the generator's corpus and expected IDs do not inflate its peak.
  RSS includes runtime overhead and has a floor set by the launcher at
  spawn. Timing starts in that launcher. Writer wall time includes startup,
  JSON decoding, document construction, commits and shutdown.
  Tantivy uses one writer thread, a 128,000,000-byte heap budget, positions
  on `body`, a raw stored ID and waits for merges. Tallyho uses `th commit`
  for one batch or `bench-th --stream` for multiple commits.
- `open_ns` covers `open_index` or opening Tantivy and obtaining a searcher.
  Each reader opens immediately after its writer exits. The OS page cache
  may be warm. The driver never flushes it.
- `runs[].queries` gives nearest-rank p50, p95 and p99 in nanoseconds.
  Each reader reuses one snapshot. For each query it runs exact first,
  then top-k without a count. `first_ns` measures each mode’s first call
  separately. Only the subsequent `repeats` calls contribute to percentiles.
  `first_cold` is true only for the first exact query (`rare_term`) on
  a reader with no prior document read. Even the first top-k call follows an
  exact search for the same query. This flag says nothing about the OS
  page cache. The driver reports `null` for both fields with older readers
  that omit them.
- Outside the timer, both current readers check each repetition against
  the first call: every ID (Tantivy document address) and score in rank
  order, plus the total for exact searches. The driver also decodes
  requests and constructs Tantivy query objects outside the timer.
- `--native` measures Rust `Searcher::search` directly. `--binding`
  measures `Searcher.search` through Python and includes binding overhead.
  Both Tantivy paths return document addresses; fetching stored IDs and
  accessing Python hit lists happen outside the timer. Tallyho returns
  stable IDs directly and plans inside the call.

## Standalone Tallyho reader

Pass an existing Tallyho index directory and one JSON request on stdin:

```sh
./bench-th --json "$index" <<'JSON'
{"repeats":101,"queries":[{"limit":20,"clauses":[{"field":"body","text":"w0"}]}]}
JSON
```

The response includes `open_ns`, `documents`, `segments` and parallel
`exact` and `top_k` arrays in input order. Each entry contains `first_ns`,
`first_cold`, the first call’s hits with IDs and scores, and the three warm
latency percentiles. Only `exact` reports a numeric total. Requests are
limited to 1 MiB and 1–100,000 repetitions.

By default the counted search runs first for each query. Set the
top-level `"top_first":true` to time top-only search first. Only the
first collector of the first query can have `first_cold:true`. To
compare both first calls, start a separate process for each order with
one query. This gives each collector a fresh reader; cached file pages
can still affect both. Both collectors must agree on every hit ID and
score bit in rank order.

These optional top-level flags default to `false`:

| Set to `true` | Timed operation | Use for |
| --- | --- | --- |
| `parallel_open` | `open_ns`: `open_index_parallel` | Decode segment directories concurrently |
| `cached_exact` | `exact`: `search_cached_impacts` | Repeated single terms with a total |
| `cached_impacts` | `top_k`: `top_k_cached_impacts` | Repeated single terms without a total |
| `parallel_exact` | `exact`: `search_parallel` | Posting checks and counted OR ranking |
| `parallel_top` | `top_k`: `top_k_parallel` | Posting checks with serial ranking |

The [driver](../../../bench/main.blood) rejects `cached_exact` with `parallel_exact`
and `cached_impacts` with `parallel_top` (`Invalid`). Choose independently
for each collector. Both parallel collectors can run in the same trial.
See [flag tests](../../../bench/main_tests.blood) and [query eligibility](../../search/execution.md#parallel-counted-or).

[`parallel_open`](../../../tallyho/index/open_parallel.blood) works with any valid
combination. It needs 2–1,024 maps, at least two of 256 KiB or more,
and a pool width of at least two to split decoding. Otherwise opening
stays serial. Decoding uses up to 12 workers.

Use [cached impacts](../../search/execution.md#impact-summaries-and-deep-pages)
only on immutable files: reuse can hide damage to primary postings.
Either collector can warm the cache for the other.

Each repetition must reproduce the first ranking and, for counted
queries, the total. After all measurements, the driver checks alternate
counted results against ordinary `search` on the same reader, including
totals, ordered IDs and score bits. A mismatch fails with `Corrupt`.
`Invalid` and `Corrupt` are internal errors. For either, `--json`
exits with status 1 without printing the error type.

To time a stored document read before searching, include a top-level
`"get_id":"d00000000"` with an existing ID. `get_ns` measures `get` on
that same reader, after opening and before the first query.
`first_cold` is then false throughout. Add `open_ns`, `get_ns` if present
and the first collector's `first_ns` **within each trial** before computing
percentiles. Use the [standalone update drivers](../../../tests/native-tantivy/README.md)
to measure commit, reload, search and compaction separately.

### Replay the two-million-document workload

The [0.8 comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-08.md#two-million-documents) uses
the corpus and query definitions in [tests/tantivy.py](../../../tests/tantivy.py).
These steps run just Tallyho. Use a private working directory on a
filesystem with space for the 329 MB input and two 246 MB indexes.

```sh
(
set -eu
out=$(nix-build --no-out-link bench.nix)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
python3 -ISB - "$work" <<'PY'
import json, runpy, sys
from pathlib import Path
root = Path(sys.argv[1])
driver = runpy.run_path("tests/tantivy.py")
_, tokens = driver["corpus"](root / "stream", 2_000_000, 24, 50_000)
assert tokens == 49_230_888
queries = [
    dict(limit=20, tantivy_norms=True, clauses=[
        dict(field="body", kind=kind, text=t) for t in terms
    ]) for kind, terms in driver["CASES"].values()
]
(root / "queries").write_text(json.dumps(dict(queries=queries, repeats=11)))
PY
for bin in bench-th bench-static; do
  mkdir "$work/$bin"
  "$out/bin/$bin" --stream "$work/$bin" < "$work/stream"
  "$out/bin/$bin" --json "$work/$bin" < "$work/queries" > "$bin-2m.json"
done
)
```

Each result file contains one reader run. The comparison also uses
`child` from the driver to time each process and record its peak RSS.
Use a different output filename for each trial or revision.

### Replay the rectangular workload

This workload separates opening a fresh reader from computing a page.
It writes ten batches of 10,000 rows, each with a unique ticket term,
two tags and a timestamp. The [0.7 measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-07.md)
compare a new writer, a 0.6 writer and a 0.7 reader on the 0.6 index.

Run from the root of a 0.7 checkout. The `filtered` request needs the
new reader: [0.6 drops the tag filters and inverts the range exclusion](../../compatibility.md).

```sh
(
set -eu
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
out=$(nix-build --no-out-link bench.nix)
bench="$out/bin/bench-static"
python3 -ISB - "$work" <<'PY'
import json, sys
from pathlib import Path

root = Path(sys.argv[1])

def doc(i):
    group = ("db", "api", "web", "db-test")[i % 4]
    word = "quartztrail" if i % 10 == 0 else "cedarbridge"
    return dict(id=f"archive:{i:08d}",
                text=[dict(name="title", value="Review change"),
                      dict(name="body", value=f"{word} deployment ticket{i}")],
                tags=[dict(name="dir", value="/repo/" + group),
                      dict(name="owner", value="a" if i % 3 else "b")],
                numbers=[dict(name="stamp", value=i)])

with (root / "stream").open("w") as stream:
    for first in range(0, 100000, 10000):
        print(json.dumps(dict(documents=[doc(i) for i in range(first, first+10000)])), file=stream)
recent = dict(limit=20, tie_break="stamp")
common = [recent, dict(recent, clauses=[dict(field="body", text="quartztrail")]),
          dict(recent, ranges=[dict(name="stamp", low=50000, high=99999)])]
filters = [dict(name="dir", substring=True, include=["db", "api"], exclude=["test"]),
           dict(name="owner", exclude=["b"])]
window = [dict(name="stamp", low=51000, high=70999, exclude=True)]
extra = [dict(recent, tag_filters=filters), dict(recent, tag_filters=filters, ranges=window),
         dict(common[1], tag_filters=filters, ranges=window)]
for name, cases in [("common", common), ("filtered", extra)]:
    (root / name).write_text(json.dumps(dict(queries=cases, repeats=21)))
PY
mkdir "$work/index"
"$bench" --stream "$work/index" < "$work/stream"
echo '{"queries":[],"repeats":1}' | "$bench" --json "$work/index"
"$bench" --json "$work/index" < "$work/common"
"$bench" --json "$work/index" < "$work/filtered"
)
```

The empty request gives `open_ns` without a search. The common queries
match 100,000, 10,000 and 50,000 documents. The directory filter keeps
`db` or `api` and vetoes `db-test`; excluding owner `b` leaves 33,333
rows. Excluding timestamps 51,000 through 70,999 leaves 26,666.
Adding the text term leaves 2,667. The IDs in each top 20 should be the
newest qualifying rows in descending timestamp order.

To compare versions, build `bench.nix` again with
`--arg src /absolute/path/to/0.6` and repeat in a fresh directory.
Run the old reader only on old data, with the empty and common requests.
Open the same files with 0.7 and run all three requests. Reopening an
older index leaves its encoding intact.

## Recent results

```sh
./bench-th --recent 100000 31 > recent.json
```

The [driver](../../../bench/recent.blood) builds one in-memory index. Ask for
256–100,000 rows and 1–10,000 warm repetitions. Each query returns the
first 50 IDs and the exact total. It uses a numeric `tie_break` with no
text query. The three columns put the same rows in different orders:

| Field | Value of row `i`, in seconds |
| --- | --- |
| `stamp` | `i` |
| `spread` | `(i × 48271) mod 100003` |
| `tied` | `0` |

Tallyho stores each value in nanoseconds. Each field runs once over all
rows and once with the tag `group=b`, which excludes multiples of four.
Equal numbers sort by ID in ascending byte order (`doc10` precedes `doc2`).

For each case, compare `search` with `exhaustive` on the same row set.
Both include planning, ranking and result construction. Only the first
call to `search` has `first_cold=true`; the index is already in memory.
The p50, p95 and p99 exclude that first call for each method and case.
The driver checks every repeated page, compares totals with `count` and
the fixture, and compares IDs and scores with `search_exhaustive` and
`top_k`. See [how the scan skips pages](../../storage/packed.md#count-a-tag-or-show-recent-hits)
and the [measurements](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/portable.md#recent-results).
