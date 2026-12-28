# Text posting benchmark

Run one fresh process per index option and revision. Build both revisions
with the same benchmark sources, Blood version and release flags:

```sh
blood test bench/
blood build --release --opt 3 measure.main -o ./bench-th
./bench-th --text-options basic 131 3 2
```

Arguments: `--text-options basic|freq|position DOCUMENTS MULTIPLICITY [REPEATS]`.
Documents and timed searches per term range from 1 to 100000; repeats default
to 101. Multiplicity ranges from 1 to 1024. The whole batch must fit in
memory and the temporary filesystem must hold the index. Start small:
combining the largest settings may exhaust memory or exceed engine limits.
Exit status 2 means invalid arguments; 1 means the run or output failed.

## Compare revisions on Linux

Put the binaries at `./before` and `./after`. Record their revisions,
compiler version, CPU and memory limits, and temporary filesystem. Run this
loop on an otherwise idle machine. It alternates order within each pair,
runs one process at a time and prints one JSON record per process.

```sh
python3 -ISB - <<'PY'
import json, os, subprocess, time
for n in (1000, 10000):
    for m in (1, 16):
        for mode in ("basic", "freq", "position"):
            for pair in range(6):
                order = ("./before", "./after")
                for binary in (order[::-1] if pair % 2 else order):
                    cmd = [binary, "--text-options", mode, str(n), str(m), "101"]
                    start = time.monotonic_ns()
                    child = subprocess.Popen(cmd, stdout=subprocess.PIPE)
                    with child.stdout as stream:
                        raw = stream.read()
                    # wait4 returns resource use for this child alone.
                    _, status, usage = os.wait4(child.pid, 0)
                    child.returncode = os.waitstatus_to_exitcode(status)
                    elapsed = time.monotonic_ns() - start
                    if child.returncode:
                        raise SystemExit((cmd, child.returncode))
                    print(json.dumps(dict(json.loads(raw), binary=binary, pair=pair,
                          wall_ns=elapsed, peak_kib=usage.ru_maxrss,
                          user_s=usage.ru_utime, system_s=usage.ru_stime)), flush=True)
PY
```

Discard pair 0 as warm-up. Compare paired changes and their spread for each
mode and workload separately. Wall time and peak RSS cover the whole process,
including input generation, checksums, searches and temporary index cleanup.
Small RSS readings can include the launcher’s pre-exec footprint. On tmpfs,
commit times reflect memory-backed writes.

## What to check

Document `i` (zero-based) has a fixed-width ID and one indexed, unstored
`body` with default norms. Each repetition adds `common`, `bucket{i % 10}`,
`group{i % 97}` and `shard{i % 257}`, followed by a single `item{i}` per
document. Thus multiplicity changes token count while preserving document
frequencies. Compare `input` (body bytes and CRC32 over successive ID/body
pairs), `tokens` and match counts across all modes at the same size.

`commit_ns` times one `commit_typed` call after generation. `open_ns` and
`verify_ns` time opening and verifying that snapshot once. `bytes` sums
segment files and `CURRENT`. Check `segments` when interpreting size and
latency. Searches follow verification, so the reader is warm. Each term gets
one untimed exact search followed by `repeats` timed calls. Percentiles use
nearest ranks in nanoseconds. The benchmark checks totals and returned
lengths for all calls: `common` matches every document, `bucket0` matches
ceil(documents / 10), `item0` matches one and `absent` matches none.

Compare `hits_crc32` per term across revisions for the same mode. It covers
the JSON array of up to ten ranked IDs and scores from the untimed call.
`basic` treats repeated terms as one occurrence, so scores can differ from
`freq` and `position`. These term searches do not measure phrase evaluation.

## Direct encoding results

Two paired experiments compared the [packed encoders](../../storage/builder.md) with
their immediate predecessors. The first changed `basic` and `freq` to
accumulate per-row counts and encode those directly. The second changed
`position` to encode the original packed hits directly. Each comparison
used the same input, query harness and release flags on both sides.
Every run verified its snapshot. The segment count (one), byte size,
token counts, input checksum, match counts and ranked-hit checksums agreed
within each pair.

| Documents × repeats per word | Option | Commit ms, before → after | Paired change | Peak KiB, before → after | Paired change |
|---|---|---:|---:|---:|---:|
| 35,000 × 1 | basic | 72.69 → 71.11 | −1.71% | 61,672 → 59,324 | −3.84% |
| 35,000 × 1 | freq | 73.56 → 71.66 | −3.01% | 61,998 → 59,676 | −3.75% |
| 35,000 × 1 | position | 76.31 → 72.12 | −3.56% | 62,402 → 61,196 | −1.94% |
| 24,000 × 12 | basic | 188.00 → 176.47 | −6.15% | 99,080 → 87,772 | −11.46% |
| 24,000 × 12 | freq | 187.51 → 178.59 | −5.04% | 98,190 → 88,340 | −10.07% |
| 24,000 × 12 | position | 200.81 → 194.10 | −3.12% | 103,030 → 101,680 | −1.28% |
| 5,000 × 64 | basic | 202.28 → 192.64 | −4.65% | 49,570 → 38,642 | −22.04% |
| 5,000 × 64 | freq | 202.76 → 193.39 | −4.62% | 49,524 → 38,644 | −22.00% |
| 5,000 × 64 | position | 212.90 → 209.68 | −1.78% | 52,676 → 51,092 | −3.02% |

Times and whole-process peak RSS are medians. Each percentage is the
median of per-pair changes, so it can differ from the ratio of medians.
Runs used Blood 0.0.19 (`f147a5ac`), `--release --opt 3`, Linux x86-64,
one pinned CPU, a 4 GiB memory limit and tmpfs. Each run used 13 timed
searches per term. One warm-up pair preceded six measured pairs for each
reduced mode and ten for `position`, alternating order. The largest memory
saving came from coalescing repeats. The `position` encoder still keeps
every occurrence. These are synthetic writes on a shared host.
