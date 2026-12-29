# Typed JSON storage study

`--json-study` compares a registered JSON object (`meta`) with flat typed
fields carrying the same price and description. Each invocation writes one
fresh segment, opens and verifies it, checks searches and point reads, emits
one JSON object, then removes the temporary index.

```sh
blood test bench/json_study_tests.blood --engine native --release
blood build --release --opt 3 measure.main -o ./bench-th
./bench-th --json-study json fixed both hidden 4096 51
```

Arguments: `flat|json short|fixed|varied|unique|deep fast|both hidden|stored DOCUMENTS REPEATS`.
The `unique` and `deep` cases require `json`.
Use 1–100000 documents and 1–10000 repeats. The batch must fit memory and one
segment. Exit status 2 indicates invalid arguments; 1 indicates a run failure.

- IDs start at `d00000000`. Row *i* has `price` = *i* modulo 10 and text
  `bright red cotton shirt size medium batchN`, where N = *i* modulo 7.
  The text key is `t`, `product_description_100`, or one of 16 equal-length
  keys ending in 100–115 in rotation. Flat schemas declare all possible keys.
  `unique` uses `product_description_i` with the row number in place of `i`.
  `deep` puts the fixed key under `product.catalog.details.en`. The price
  stays at the root in both cases.
- Both layouts enable fast access. `both` adds indexing. `stored` exposes the
  original JSON object or both flat fields via `get_typed`; `hidden` checks
  for empty fields. Neither sets `retain_source`.
- Commit includes projection and publication, excluding fixture construction.
  Open follows commit on the same filesystem. Verification precedes reads.
  Each exact-total search requests ten hits and checks the total and replayed
  ranking against a separately timed first call. Range selects price zero through
  the fast API; term scores `cotton` on the first text key when indexed.
  The varied term matches every sixteenth row, starting at zero. The
  unique term matches one row. The others match every row.
- Point reads sample `(7919 × j) mod DOCUMENTS`, starting at zero. Each fast
  price lookup precedes a typed fetch of the same ID. Validation runs outside
  the timers. Timings are in nanoseconds. Searches and point reads use
  nearest-rank p50: for an even number of repeats, the lower of the two
  middle samples. Sizes are logical file lengths:
  `bytes = manifest + 16 + header + postings + records + fst`, using the
  [segment framing](../../storage/format.md) to split the file after timing.

## Reproduce the matrix

Run on Linux with a single allowed CPU selected below. Keep competing
benchmarks off that CPU. Each process produces a separate sample.

```sh
python3 -ISB - <<'PY'
import os,subprocess,itertools,random,json
cpu=min(os.sched_getaffinity(0))
os.sched_setaffinity(0,{cpu})
assert os.sched_getaffinity(0)=={cpu}

cases=list(itertools.product(["flat","json"],["fixed","varied","short"],["fast","both"],["stored","hidden"]))
rng=random.Random(39)
for r in range(3):
    rng.shuffle(cases)
    for case in cases:
        row=json.loads(subprocess.check_output(["./bench-th","--json-study",*case,"4096","51"]))
        print(json.dumps(row),flush=True)
PY
```

## Results with inline paths

The original format 11 measurements below used inline paths. The current
writer chooses the [path dictionary](#path-dictionary-results) for repeated
keys, so running the same matrix now yields smaller JSON headers.

For the fixed key with indexing and fast access, JSON took **2.28× the
space** of the flat fields. The original object in the record explains
548,864 bytes of the 850,128-byte difference. Hiding fields saved no
record bytes. Point reads of a single price were much cheaper than
reconstructing a document, even with no visible fields.

Blood 0.0.19 (`f147a5ac`), release opt 3, Linux x86-64, Intel Core Ultra
7 356H, CPU 0, 4 GiB memory limit and tmpfs. The table shows medians
across three fresh processes per case (4096 documents, 51 samples per
operation). Search and point-read columns summarize process p50s.
Sizes were identical across repetitions. Treat the times as warm synthetic
measurements: CPU affinity does not exclude other workloads and tmpfs
does not measure durable disk latency.

| Layout, keys, access | Retrieval | Bytes | Commit ms | Open ms | Range µs | Term µs | Fast µs | Get µs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| flat fixed both | hidden | 661629 | 8.66 | 0.97 | 78.69 | 83.91 | 0.16 | 0.65 |
| flat fixed both | stored | 661627 | 8.77 | 0.97 | 78.79 | 85.30 | 0.20 | 0.71 |
| flat fixed fast | hidden | 487915 | 4.24 | 0.70 | 78.73 | — | 0.09 | 0.55 |
| flat fixed fast | stored | 487913 | 4.26 | 0.71 | 77.26 | — | 0.09 | 0.61 |
| flat short both | hidden | 481075 | 8.31 | 0.91 | 79.81 | 83.47 | 0.16 | 0.59 |
| flat short both | stored | 481073 | 8.45 | 0.90 | 79.41 | 83.50 | 0.14 | 0.69 |
| flat short fast | hidden | 397759 | 4.01 | 0.68 | 72.90 | — | 0.09 | 0.53 |
| flat short fast | stored | 397757 | 4.11 | 0.68 | 75.69 | — | 0.09 | 0.62 |
| flat varied both | hidden | 686598 | 8.84 | 1.44 | 80.01 | 8.49 | 0.11 | 1.34 |
| flat varied both | stored | 686581 | 8.87 | 1.44 | 79.71 | 8.52 | 0.12 | 1.41 |
| flat varied fast | hidden | 490285 | 4.37 | 1.00 | 78.89 | — | 0.10 | 1.28 |
| flat varied fast | stored | 490268 | 4.26 | 1.02 | 77.67 | — | 0.09 | 1.31 |
| json fixed both | hidden | 1511757 | 16.00 | 2.26 | 107.58 | 63.28 | 0.28 | 4.53 |
| json fixed both | stored | 1511756 | 16.28 | 2.34 | 107.67 | 62.94 | 0.27 | 4.53 |
| json fixed fast | hidden | 1306958 | 12.70 | 1.47 | 112.44 | — | 0.30 | 3.45 |
| json fixed fast | stored | 1306957 | 12.38 | 1.47 | 112.64 | — | 0.31 | 3.46 |
| json short both | hidden | 1241421 | 15.12 | 2.04 | 115.45 | 62.54 | 0.26 | 4.36 |
| json short both | stored | 1241420 | 15.19 | 2.07 | 114.88 | 62.75 | 0.27 | 4.46 |
| json short fast | hidden | 1032526 | 11.44 | 1.26 | 112.41 | — | 0.27 | 3.34 |
| json short fast | stored | 1032525 | 11.60 | 1.24 | 111.29 | — | 0.25 | 3.26 |
| json varied both | hidden | 1511757 | 16.02 | 2.41 | 118.09 | 5.35 | 0.29 | 4.29 |
| json varied both | stored | 1511756 | 16.18 | 2.47 | 111.02 | 5.69 | 0.28 | 4.33 |
| json varied fast | hidden | 1306958 | 12.84 | 1.44 | 106.91 | — | 0.27 | 3.48 |
| json varied fast | stored | 1306957 | 12.57 | 1.42 | 112.16 | — | 0.28 | 3.50 |

## Where the bytes go

Fixed key, hidden fields. Add 16 framing bytes per segment to the totals.

| Layout | Manifest | Header | Postings | Records | FST |
| --- | ---: | ---: | ---: | ---: | ---: |
| Flat fast | 386 | 376921 | 0 | 110592 | 0 |
| Flat both | 384 | 483918 | 66573 | 110592 | 146 |
| JSON fast | 260 | 647226 | 0 | 659456 | 0 |
| JSON both | 259 | 852026 | 0 | 659456 | 0 |

- **Records:** 161 bytes/row for JSON versus 27 for flat. The JSON
  [record](../../storage/format.md#data) keeps the original object for replay.
  [`get_typed`](../../../tallyho/fields/typed_index.blood) checks the projection
  against that object even when `stored` is false. Changing visibility
  here only changes manifest lengths (`false` versus `true`).
- **Paths:** switching from one description key to 16 of equal length
  left JSON sizes unchanged. Shortening it by 22 bytes saved 22 record
  bytes and 44 header bytes per indexed row. [Path encoding](../../../tallyho/json/json_fields.blood)
  writes `_` and two hex digits per key byte. Fast-only rows also saved
  one byte in the packed row length when it fell below 128.
- **Projection:** from the [packed layout](../../../tallyho/json/json_directory.blood),
  a fixed fast row costs 139 bytes: 2 for row length, 8 for vector and
  field metadata, 60 for the two length-prefixed paths, 12 for flags and
  sequence counts, 11 for numeric keys and 46 for the string (42 bytes
  plus length, ordinal, extent and token count). The nonnegative price
  uses one signed byte plus a ten-byte zigzag varint for the sign-bit-flipped
  unsigned key. Both domains preserve the same integer.
- **Tokens:** enabling indexing added exactly 204800 header bytes, or
  50 per row: 36 analyzed text bytes plus seven lengths and seven
  positions, alongside the decoded string. JSON [term lookups](../../../tallyho/json/json_postings.blood)
  can use a snapshot cache built from the projection. No ordinary
  posting or FST bytes were written for JSON in these cases.

## Path dictionary results

The [current writer](../../storage/format.md#json-path-dictionary) stores the two
fixed paths once per segment when the estimated saving justifies it.
For 5,000 indexed and fast rows, two one-byte IDs replace 60 bytes per
row. The table costs 61 bytes, so the file shrinks by **289,939 bytes**
before any change in row length prefixes. In the fast-only case the
shorter row also saves one length byte per document. Stored records
still contain the original objects for replay.

The table compares inline paths with the first dictionary implementation
on stored JSON. Each cell shows the median before → after across five
fresh processes, each with 5,000 documents and 101 reads per operation.
Both builds used Blood 0.0.19, `--release --opt 3`, identical benchmark
source and the same glibc. RSS is peak memory for the entire process.
The times are directional; the two builds ran in separate batches.

| Keys, access | Total bytes | Commit ms | Open ms | Get p50 µs | Peak RSS KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| fixed both | 1,845,332 → 1,555,393 | 35.14 → 27.59 | 3.91 → 4.13 | 4.17 → 4.16 | 22,816 → 22,208 |
| varied both | 1,845,332 → 1,556,113 | 28.36 → 27.22 | 3.59 → 4.36 | 4.15 → 4.11 | 22,864 → 22,192 |
| unique both | 1,857,002 → 1,811,889 | 29.32 → 30.78 | 5.87 → 6.07 | 4.31 → 4.19 | 26,724 → 26,892 |
| deep both | 3,190,332 → 1,950,587 | 42.23 → 39.97 | 6.21 → 6.00 | 5.80 → 5.79 | 32,372 → 28,784 |
| fixed fast | 1,595,333 → 1,300,394 | 21.95 → 20.35 | 2.49 → 2.50 | 3.37 → 3.33 | 20,852 → 19,988 |

Deep paths saved 38.9% of total bytes. Unique description keys still
shared `price`, saving 2.4%, with a 5.0% higher median commit time.
The five-row fixed control stayed inline at 2,177 bytes. Opening varied
keys took 21.4% longer in this run (3.52–4.22 ms inline, 4.19–4.56 ms
with IDs). Budget separately for opening and for reads on an open index.

Run the same shapes on the current build:

```sh
for keys in fixed varied unique deep; do
  ./bench-th --json-study json "$keys" both stored 5000 101
done
./bench-th --json-study json fixed fast stored 5000 101
./bench-th --json-study json fixed both stored 5 101
```
