# Native Tantivy comparisons

The optional Rust project runs the `tests/tantivy.py` workload directly
against Tantivy and tests phrase slop on JSON paths. From the repository
root on Linux, with Nix and trusted Cargo dependencies available locally:

```sh
cli=$(nix-build --no-out-link default.nix)
target=${CARGO_TARGET_DIR:-"$PWD/tests/native-tantivy/target"}
cargo build --frozen --release --manifest-path tests/native-tantivy/Cargo.toml --target-dir "$target"
export PATH="$target/release:$PATH"
json-slop | python3 -ISB tests/native_json_slop.py "$cli/bin/th"
```

`json-slop` constructs queries with Tantivy's Rust API. The check compares
45 cases against both Tallyho JSON phrase predicates, including positive
slop, explicit positions, repeated terms and boundaries between values.

## Benchmark commands

The commands below print one JSON object each. Use a fresh directory for each index.

```sh
printf '%s\n' \
  '{"documents":[{"id":"d00000000","text":[{"name":"body","value":"database migration"}]}]}' \
  '{"documents":[{"id":"d00000001","text":[{"name":"body","value":"quasar"}]}]}' \
  | native-tantivy build ./tv
printf '%s\n' '{"repeats":101,"queries":[{"limit":20,"clauses":[{"field":"body","kind":"term","text":"quasar"}]}]}' \
  | native-tantivy read ./tv
native-tantivy get ./tv 100 173
```

`build` accepts one or more JSON batches, one compact object per line, up to
256 MiB per line excluding the newline. `stream` accepts up to 32 MiB per
line and commits **each** batch to match `bench-th --stream`.
The parser holds one batch at a time, so split large corpora before sending
them. Each row has a raw indexed and stored `id` and one stored `body` with
positions. The writer uses one indexing thread, a 128,000,000-byte budget and
the default merge policy. `build` commits once at EOF. Both wait for merges.
Wall time includes JSON decoding. A failed build can leave an index directory.

`read` accepts the comparison driver's subset of `bench-th --json`. Supply
1–100,000 repeats and a positive limit per query. Clauses use `body` and
canonical tokens: 1–39 lowercase ASCII letters or digits per token, with
exactly one ASCII space between phrase tokens. The native comparator accepts
up to 256 clauses per query and up to 1,024 filters (tags and ranges combined).
Multiple clauses are ORed. `term` matches one token,
`phrase` requires 2–1,024 tokens, and
`fuzzy_prefix` permits one edit, counting a transposition as one edit.
Tantivy always uses its own field norms. Other Tallyho options are ignored.

`open_ns` covers opening the index and obtaining a reader and searcher.
For each query, `exact` collects ranked hits and a count together, followed
by `top_k` collecting ranked hits alone (`total: null`). Only the first
exact search has `first_cold: true`; the OS page cache may already be warm.
`first_ns` is separate from the nearest-rank p50, p95 and p99 over repeats.
Each repeat must reproduce the first result's ordered addresses, scores and
count for that mode. Query and collector construction, validation and stored
ID retrieval happen outside the search timer.

`score ROOT` takes a single query with `allowed_ids` (up to 10,000). It
locates those IDs in the synthetic corpus and seeks each document with the
original scorer. It fails on unmatched or ambiguous IDs. The driver uses this
outside timed sections to check cutoffs when the two engines return different
IDs. Ties in one engine need not be ties in the other.

`get ROOT COUNT SEED` expects contiguous IDs starting at `d00000000`.
It uses the `bench/store.blood` schedule (seed zero for sequential reads,
1–2,147,483,646 for random reads). The limits are 100,000,000 documents
and 1,000,000 reads. After one warm-up pass it times the same keys again,
including raw ID lookup with an unscored term query, stored document retrieval,
ID checks and CRC32 over consecutive ID and body bytes. Compare `digest` with
the Blood run on the same corpus and schedule. The two native passes must agree.

## Multi-field ticket replay

From the repository root, keep `native-tantivy` on `PATH` as above.
Use release builds of `th` and `bench-th` from the same revision. Run
a small complete membership check first, then a fresh top-20 trial:

```sh
cli=$(nix-build --no-out-link default.nix)
bench=$(nix-build --no-out-link bench.nix)
python3 -ISB tests/multifield.py "$cli/bin/th" "$bench/bin/bench-th" --native native-tantivy \
  --size 511 --batch-size 64 --limit 511 --repeats 2 > tickets-check.json
python3 -ISB tests/multifield.py "$cli/bin/th" "$bench/bin/bench-th" --native native-tantivy \
  --size 100000 --batch-size 10000 --limit 20 --repeats 21 > tickets.json
```

The second command uses the [rectangular workload's](../../docs/benchmarks/methods/search.md#replay-the-rectangular-workload)
commit schedule. Seed 173 varies title and body lengths and timeout
frequency. Each body includes a unique ticket token. Both writers take the
same JSON lines, commit once per line and store every field. The driver
checks document and batch counts for both writers and the commit count
for Tantivy. Tallyho reports the resulting index generation.

`multi-stream ROOT` uses the `stream` writer settings. It expects `id`, `text` (title,
body), `tags` (repo, owner) and `numbers` (stamp), in that array order.
Tantivy indexes text with positions, indexes IDs and tags as raw strings
and uses an i64 fast field for stamp. Automatic merges can leave different
segment counts despite equal publication counts.

`multi-read ROOT` takes the `queries` and `repeats` request used by
`bench-th --json`. Use the same canonical text tokens as `read` for all native
commands, including `updates` and `audit`. The output of the Python driver includes each request
under `cases`. The seven cases cover title and body terms, an exact body
phrase, a cross-field OR, two exact tags together, an inclusive stamp
range and the OR intersected with both tags and the range. Filters
contribute zero score. Filter-only hits all tie; there is no recency sort.
The driver enables Tallyho's `tantivy_norms`.

`engines` reports process wall time, peak RSS, writer receipts, reader
open time, segment counts and logical file bytes. `queries` gives first
and warm exact and top-k timings as for `read`. Tallyho plans and returns
IDs inside its timer. Tantivy builds queries before timing and resolves
addresses to stored IDs afterward. Neither timer fetches full ticket
payloads for display. Readers follow writers without flushing OS caches.

The driver checks totals and returned IDs against the fixture and compares
collectors. Tallyho must break ties by ascending ID, so filter-only pages
must start with the first matching IDs. Tantivy may return different tied
IDs in a different order. Text hits must score above zero and filter-only
hits must score zero. The driver re-scores combined hits without filters.
When the full OR fits on one page, it checks each engine's OR scores
against the sum of its title and body scores within floating-point tolerance.

The driver reports shared IDs, strict rank reversals and absolute score
differences. When pages differ, `cutoff_audit` re-scores their union via
`th search` and `score` outside the timers. A skipped higher score in that
union fails the run, as does a skipped lower ID tied at Tallyho's cutoff.
`all_tied` means every differing ID ties at each
engine's own cutoff. The top-20 run cannot detect better hits omitted by
both engines. Inspect score differences and reversals even on success.

## Check every matching score

The optional [Blood checker](../ranked.blood) calls `visit_ranked` once
per query. It checks every ID against the generator's membership files,
then compares the counted page and `top_k` with those scores, including
the ascending-ID tie-break. The 0.16 driver also checks `search_parallel`,
`top_k_parallel`, `search_cached_impacts` and `top_k_cached_impacts`
on the same reader.
It requires identical IDs and score bits, and matching totals and
generations wherever the API returns them. Set `BLOOD_THREADS=6` to
exercise parallel execution on eligible queries. The score stream
format is unchanged. `native-tantivy audit ROOT SCORES` reads the
same query request on stdin. It walks Tantivy's scorers, joins by stored
ID, checks both collectors and compares the two complete rankings.
Run it outside the timing loop. It reads every stored ID and sorts each
result set twice.

This check is specific to the two generated workloads: 1 to 10,000,000
live documents, zero filter scores, no offset and a limit of 1–10,000.
Text scores must be positive in Tallyho's default precision. A very
common term's IDF can round to zero in Tantivy or with `tantivy_f32`.
The membership mask and the −1 sentinel distinguish a zero from a miss.
For the [single-precision control](../../docs/search/scoring.md#tantivy-comparisons)
set `tantivy_f32`, `tantivy_stats` and `tantivy_norms` to `true` on
each eligible query, including in `updates`. Omit `tantivy_f32` on
the fuzzy prefix probe. The flags select the behavior of Tallyho;
Tantivy keeps its own arithmetic and field statistics. Leave the extra
flags out of `multi-read`, which only accepts `tantivy_norms`.
Original IDs run from `d00000000` in order. With deletes, supply both
`original_documents` (live count through 10,000,000) and `live_ids`
(a path from the working directory or absolute). Each mask has one binary
0/1 byte per original ID. Replacements stay live; deleted IDs have zero
in every mask and −1 in each score block. The native audit separately
caps physical slots across segments at 20,000,000, including old versions.

The counted Tantivy collector must match the scorer exactly. Its top-only
collector can round a score differently. The check allows up to four
steps between positive `f32` values, reports the number of differing
scores and largest absolute difference in `tv_top_k_deltas`, and always
rejects an omitted hit above the cutoff.

Per query, `exact_f64` counts matches equal to the widened Tantivy score;
`equal_f32` and `max_f32_ulps` compare after casting Tallyho to `f32`.
`tv_top_k_witness` shows one shared ID with different `counted_bits` and
`top_bits`. `first_reversal` shows the first inversion found in descending
Tallyho order (`id`, original `th_score`, `th_f32_bits`, `tv_bits`,
`clause_bits` for each hit).
Clause scores are independent seeks in request order, zero for nonmatches;
their sum can round differently from the traversal. Bits are unsigned `f32`
bit patterns. Both witnesses default to `null`.

`tv_stats` reports native `total_docs`, `total_num_tokens` by field and
`doc_freq` by field then term for statistics requested by BM25. For a
compaction experiment, add e.g. `"token_totals":{"body":12345}` alongside
`queries` in the native audit request. Each positive `u64` must name a
fixture text field used by BM25 in at least one query. `effective_token_totals`
shows the totals used by the traversal and both collectors. Document counts,
DF and field norms stay native.

With `native-tantivy` on `PATH`, run the Bash block below from the
repository root. The default checks 511 tickets. To replay 100 edits,
set `replay=1 fixture=multi size=100000` before the block. The ordered
workloads use `fixture=ordered` and `size=2000000` or `size=10000000`.
Set `checkout` to the absolute path of another compatible source tree
to change the engine while keeping the same [drivers](../../bench.nix)
and compiler. Use a private scratch filesystem with room for two indexes,
the input stream and scores (640 MB per 10M audit).

The block prints one JSON array per audit. During a replay it also prints
each pair of timing reports as a JSON object with `th` and `tv` keys.
Redirect the block's stdout to retain the results. It removes the indexes
and score files on exit.

```bash
(
set -eu
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
fixture=${fixture:-multi}
size=${size:-511}
replay=${replay:-0}
build() { nix-build --no-out-link bench.nix --arg src "${checkout:-$PWD}" "$@"; }
bench=$(build)
ranked=$(build --argstr driver ranked)/bin/ranked-static
if [ "$replay" = 1 ]; then
  case "$fixture:$size" in
    multi:100000|ordered:2000000|ordered:10000000) ;;
    *) echo "Unsupported replay fixture" >&2; exit 2 ;;
  esac
  changes=$(build --argstr driver changes)/bin/changes-static
  updates=$(build --argstr driver updates)/bin/updates-static
fi
python3 -ISB - "$work" "$fixture" "$size" <<'PY'
import json, runpy, sys
from pathlib import Path
w, mode, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
if not 1 <= n <= 10_000_000:
    raise ValueError("invalid fixture size")
if mode == "multi":
    m = runpy.run_path("tests/multifield.py")
    cases = m["workload"](n, 20)
    expected = m["generate"](w/"stream", n, 120 if n == 511 else 10000, cases)
elif mode == "ordered":
    d = runpy.run_path("tests/tantivy.py")
    expected, _ = d["corpus"](w/"stream", n, 24, 50000)
    cases = {name: dict(limit=20, tantivy_norms=True, clauses=[
        dict(field="body", kind=kind, text=t) for t in terms
    ]) for name, (kind, terms) in d["CASES"].items()}
else:
    raise ValueError("use multi or ordered")
for i, name in enumerate(cases):
    (w/f"mask-{i:02}").write_bytes(expected[name].bits)
request = dict(queries=list(cases.values()), repeats=3)
(w/"queries").write_text(json.dumps(request, separators=(",", ":")))
PY
prefix=
if [ "$fixture" = multi ]; then prefix=multi-; fi
mkdir "$work/th"
"$bench/bin/bench-static" --stream "$work/th" < "$work/stream" >&2
native-tantivy "${prefix}stream" "$work/tv" < "$work/stream" >&2
audit() {
  "$ranked" "$work/th" "$1" "$2"/mask-* > "$3"
  sha256sum "$3" >&2
  native-tantivy audit "$work/tv" "$3" < "$1"
}
audit "$work/queries" "$work" "$work/scores"
[ "$replay" = 1 ] || exit 0
mkdir "$work/changed"
"$changes" "$size" "$work/changed" "$work"/mask-* > "$work/batches"
python3 -ISB - "$work" "$size" <<'PY'
import json, sys
from pathlib import Path
w, n = Path(sys.argv[1]), int(sys.argv[2])
queries = json.loads((w/"queries").read_bytes())["queries"]
batches = json.loads((w/"batches").read_bytes())
def save(name, **request):
    (w/name).write_text(json.dumps(request, separators=(",", ":")))
for phase in ("mixed", "compact"):
    save(phase, queries=queries if n == 100000 else queries[:4],
         batches=batches if phase == "mixed" else [], compact=phase == "compact")
for mode in ("live", "physical"):
    qs = queries if mode == "live" else [dict(q, tantivy_stats=True) for q in queries]
    save(mode, queries=qs, repeats=3, original_documents=n, live_ids=str(w/"changed/live"))
PY
for phase in mixed compact; do
  "$updates" "$work/th" < "$work/$phase" > "$work/th.json"
  native-tantivy updates "$work/tv" < "$work/$phase" > "$work/tv.json"
  python3 -ISB - "$work" "$size" "$phase" <<'PY'
import json, sys
from pathlib import Path
w, n, phase = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
reports = {key: json.loads((w/f"{key}.json").read_bytes()) for key in ("th", "tv")}
batches = json.loads((w/"batches").read_bytes())
edits = [[int(key[1:]) for key in b["deletes"] + [d["id"] for d in b["documents"]]] for b in batches]
assert len(edits) == 100 and len({i for step in edits for i in step}) == 1000
expected = [[] for _ in range(101)]
for j in range(7 if n == 100000 else 4):
    name = f"mask-{j:02}"
    before, after = (root/name for root in (w, w/"changed"))
    old, new = before.read_bytes(), after.read_bytes()
    total = old.count(b"\x01")
    expected[0].append(total)
    for i, step in enumerate(edits, 1):
        total += sum(new[k] - old[k] for k in step)
        expected[i].append(total)
    assert total == new.count(b"\x01")
labels = ["open"] + (["commit"] * 100 if phase == "mixed" else ["compact"])
for rows in reports.values():
    assert [row["phase"] for row in rows] == labels
    for i, row in enumerate(rows):
        step = i if phase == "mixed" else 100
        assert row["documents"] == n - 2 * step
        assert [s["total"] for s in row["samples"]] == expected[step]
print(json.dumps(reports, separators=(",", ":")))
PY
  for mode in live physical; do
    scores="$work/$phase-$mode.bin"
    audit "$work/$mode" "$work/changed" "$scores"
    if [ "$mode" = physical ]; then rm "$scores"; fi
  done
done
cmp "$work/mixed-live.bin" "$work/compact-live.bin"
)
```

For each query the binary stream contains the hit count as a little-endian
`u64`, then one little-endian `f64` per original ID, with −1 for a
nonmatch. Compare the stream hashes across Tallyho versions. The audit
returns one object per query. `strict_pairs` excludes pairs tied in either
engine. `reversed` counts strict pairs in opposite order. `witness`, when
present, gives the pair with the largest inverted Tantivy score gap as
two `[Tallyho score, Tantivy score, numeric ID]` triples. `tallyho_page`
and `tantivy_page` apply the same ascending-ID tie-break to both rankings.
The actual Tantivy collectors may choose different IDs tied at the cutoff.

## Replay replacements and deletes

Set `replay=1` in the [full score check](#check-every-matching-score).
[Changes](../changes.blood) expects clean masks in the exact query order
above. Each mask must be a regular file with one byte per original ID,
either 0 or 1. The generator checks every mask before writing any output.
Each of 100 commits replaces eight IDs and deletes two, all distinct.
This allows the script to compute each intermediate count from the
initial and final masks. It checks both engines after opening, every
commit and compaction. Timed probes use all seven ticket queries or
the first four ordered queries. The full ordered audits use all eight.

[Updates](../updates.blood) and `native-tantivy updates` validate the
replacement fields against the fixture layout before the first write.
Use only these generated requests on disposable indexes. The two
processes commit independently. If either fails, discard both copies.
They time writes, reader reloads, counted searches and top-only searches
separately. Tantivy disables automatic merges during updates and explicitly
merges searchable segments at compaction. Its search timer excludes stored
ID lookups. Tied pages can differ. `tantivy_stats` switches Tallyho from
live to physical scoring statistics; Tantivy uses its own statistics
throughout. Obsolete versions can affect physical scores until a merge.
The `cmp` checks that compaction preserved every Tallyho live score.

### Measure a Tallyho writer

The optional [Blood driver](../updates.blood) also accepts:

```text
updates-static ROOT [--writer] [--io] < mixed
updates-static --memory START_DIR END_DIR [--writer] < cheap
```

For each durable replay, use a fresh writable copy of the clean index
as `ROOT`. By default the driver calls `commit` for each batch.
`--writer` opens one buffered writer, validates all batches against its
limits before the first commit and includes the upserts and deletes in
each timed write. `--io` adds an `io` object to each write step with
elapsed nanoseconds in locks, file syncs and directory syncs, both sync
counts and bytes passed to `write_all`. The timers include observation
overhead. Bytes describe application writes before filesystem compression
or write amplification. Reloads and searches have separate timers.

`--memory` needs two quiescent directories: the clean index and the
result of a successful durable replay of the same batches. It checks
the request against the clean index, then runs 15 independent append
replays in `std.sys.MemFs`. Each starts with `LOCK` and `CURRENT`.
The generated batches do not need to read existing segments. Every
pass compares the final manifest and all new segment files byte for
byte with the durable replay (64 MiB total limit). Output is one array
of commit times in nanoseconds per pass. This mode skips searches,
reloads and device waits and rejects compaction and `--io`.
