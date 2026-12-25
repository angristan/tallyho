"""Persistent search comparison. See docs/benchmark.md for the isolated invocation."""

import argparse
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from time import perf_counter_ns as clock


SEED = 173
HEAP = 128_000_000
CASES = {
    "rare_term": ("term", ["quasar"]),
    "dense_term": ("term", ["w0"]),
    "rare_or": ("term", ["quasar", "nebula", "pulsar"]),
    "dense_or": ("term", ["w0", "w1", "w2", "w3"]),
    "fuzzy_prefix": ("fuzzy_prefix", ["migart"]),
    "phrase": ("phrase", ["database migration"]),
    "dense_phrase": ("phrase", ["w0 w1"]),
    "miss": ("term", ["absent"]),
}


def corpus(path, size, length):
    rng = random.Random(SEED)
    vocab = [f"w{i}" for i in range(16384)]
    weights = [(i + 1) ** -1.12 for i in range(len(vocab))]
    for i in range(1, len(weights)):
        weights[i] += weights[i - 1]
    expected = {name: set() for name in CASES}
    tokens = 0
    with path.open("w") as stream:
        stream.write('{"documents":[')
        for i in range(size):
            key = f"d{i:08d}"
            words = rng.choices(vocab, cum_weights=weights,
                                k=rng.randint(length // 2, length * 3 // 2))
            if i % 97 == 0:
                words.append("quasar")
            if i % 113 == 1:
                words.append("nebula")
            if i % 137 == 2:
                words.append("pulsar")
            if i % 11 == 0:
                words.extend(["database", "migration"])
            elif i % 7 == 0:
                words.extend(["migration", "database"])
            elif i % 5 == 0:
                words.append("migratory")
            tokens += len(words)
            body = " ".join(words)
            unique = set(words)
            for name, (kind, terms) in CASES.items():
                if kind == "phrase":
                    match = f" {terms[0]} " in f" {body} "
                elif kind == "fuzzy_prefix":
                    # Only these two vocabulary entries start with a one-edit match.
                    match = bool(unique & {"migration", "migratory"})
                else:
                    match = not unique.isdisjoint(terms)
                if match:
                    expected[name].add(key)
            if i:
                stream.write(",")
            stream.write(json.dumps(dict(id=key, text=[dict(name="body", value=body)])))
        stream.write("]}")
    return expected, tokens


def build_tv(tv, root):
    builder = tv.SchemaBuilder()
    builder.add_text_field("body", stored=True, index_option="position")
    builder.add_text_field("id", stored=True, tokenizer_name="raw", index_option="basic")
    index = tv.Index(builder.build(), root, reuse=False)
    writer = index.writer(heap_size=HEAP, num_threads=1)
    for row in json.load(sys.stdin)["documents"]:
        writer.add_document(tv.Document(id=row["id"], body=row["text"][0]["value"]))
    writer.commit()
    writer.wait_merging_threads()
    return {}


def tv_query(tv, schema, clauses):
    queries = []
    for c in clauses:
        text = c["text"]
        if c["kind"] == "phrase":
            q = tv.Query.phrase_query(schema, "body", text.split())
        elif c["kind"] == "fuzzy_prefix":
            q = tv.Query.fuzzy_term_query(schema, "body", text, distance=1,
                                          transposition_cost_one=True, prefix=True)
        else:
            q = tv.Query.term_query(schema, "body", text)
        queries.append((tv.Occur.Should, q))
    return queries[0][1] if len(queries) == 1 else tv.Query.boolean_query(queries)


def ranking(hits):
    return [(addr.segment_ord, addr.doc, score) for score, addr in hits]


def time_tv(searcher, query, limit, exact, repeats, first_cold):
    start = clock()
    warm = searcher.search(query, limit=limit, count=exact)
    first_ns = clock() - start
    hits = warm.hits
    expected = ranking(hits)
    samples = []
    for _ in range(repeats):
        start = clock()
        result = searcher.search(query, limit=limit, count=exact)
        samples.append(clock() - start)
        if ranking(result.hits) != expected or (exact and result.count != warm.count):
            raise ValueError("unstable Tantivy result")
        del result
    samples.sort()
    return dict(first_ns=first_ns, first_cold=first_cold, total=warm.count if exact else None,
                hits=[dict(id=searcher.doc(addr).get_first("id"), score=score)
                      for score, addr in hits],
                **{f"p{p}_ns": samples[(p * repeats - 1) // 100] for p in (50, 95, 99)})


def read_tv(tv, root):
    request = json.load(sys.stdin)
    start = clock()
    index = tv.Index.open(root)
    searcher = index.searcher()
    elapsed = clock() - start
    report = dict(open_ns=elapsed, segments=searcher.num_segments,
                  documents=searcher.num_docs, exact=[], top_k=[],
                  version=getattr(tv, "__version__", "unknown"))
    for q in request["queries"]:
        query = tv_query(tv, index.schema, q["clauses"])
        for mode in ("exact", "top_k"):
            report[mode].append(time_tv(searcher, query, q["limit"], mode == "exact",
                                        request["repeats"], not report["exact"]))
    return report


# A large corpus generator can set a child's Linux peak RSS before exec.
# Launch from a fresh interpreter and time only the engine process. Keep the
# full result in a separate file so wait4 never blocks on a full pipe.
LAUNCH = """
import os, sys, time
fd = int(sys.argv[1])
output = [(os.POSIX_SPAWN_DUP2, fd, 1), (os.POSIX_SPAWN_CLOSE, fd)]
start = time.perf_counter_ns()
pid = os.posix_spawnp(sys.argv[2], sys.argv[2:], os.environ, file_actions=output)
_, status, usage = os.wait4(pid, 0)
elapsed = time.perf_counter_ns() - start
print(os.waitstatus_to_exitcode(status), elapsed, usage.ru_maxrss,
      usage.ru_utime, usage.ru_stime)
"""


def child(command, source):
    with source.open("rb") as stdin, tempfile.TemporaryFile() as stdout:
        fd = stdout.fileno()
        metrics = subprocess.check_output(
            [sys.executable, "-ISB", "-c", LAUNCH, str(fd), *command],
            stdin=stdin, pass_fds=(fd,))
        code, elapsed, rss, user, system = metrics.split()
        status = int(code)
        if status:
            raise subprocess.CalledProcessError(status, command)
        stdout.seek(0)
        data = json.load(stdout)
    return data, dict(wall_ns=int(elapsed), peak_rss_kib=int(rss),
                      user_s=float(user), system_s=float(system))


def validate(reports, expected, limit, size):
    rows = {}
    for i, name in enumerate(CASES):
        valid = expected[name]
        row = rows[name] = dict(matches=len(valid))
        rankings = {}
        for engine, report in reports.items():
            row[engine] = {}
            for mode in ("exact", "top_k"):
                result = report[mode][i]
                hits = result["hits"]
                ids = [hit["id"] for hit in hits]
                scores = [hit["score"] for hit in hits]
                if (report["documents"] != size or
                        result.get("total") != (len(valid) if mode == "exact" else None) or
                        len(ids) != min(len(valid), limit) or len(set(ids)) != len(ids) or
                        not valid.issuperset(ids) or not all(map(math.isfinite, scores)) or
                        scores != sorted(scores, reverse=True)):
                    raise ValueError(f"{engine} {mode} {name}: invalid counts, IDs or scores")
                row[engine][mode] = {k: v for k, v in result.items() if k.endswith("_ns")}
                row[engine][mode].update(first_ns=result.get("first_ns"),
                                         first_cold=result.get("first_cold"))
                if mode == "exact":
                    rankings[engine] = dict(zip(ids, scores))
                elif engine == "tallyho" and hits != report["exact"][i]["hits"]:
                    raise ValueError(f"{name}: Tallyho collectors disagree")
        a, b = rankings["tallyho"], rankings["tantivy_py"]
        shared = a.keys() & b.keys()
        # Count strict reversals only; either engine may tie a pair.
        pairs = reversals = 0
        for j, x in enumerate(a):
            if x in shared:
                for y in list(a)[j + 1:]:
                    if y in shared and a[x] != a[y] and b[x] != b[y]:
                        pairs += 1
                        reversals += b[x] < b[y]
        row.update(shared_ids=len(shared), strict_pairs=pairs, reversals=reversals,
                   max_abs_score_delta=max((abs(a[x] - b[x]) for x in shared), default=None))
    return rows


def compare(args, profile, size, length, verify):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        batch, request = root / "batch", root / "request"
        expected, tokens = corpus(batch, size, length)
        limit = size if verify else args.limit
        repeats = 1 if verify else args.repeats
        queries = [dict(limit=limit, tantivy_norms=args.tantivy_norms, clauses=[dict(field="body", kind=kind, text=t)
                                              for t in terms])
                   for kind, terms in CASES.values()]
        request.write_text(json.dumps(dict(queries=queries, repeats=repeats)))
        th, tv = root / "th", root / "tv"
        th.mkdir()
        tv.mkdir()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding, str(tv)]
        reports, metrics = {}, {}
        for engine, directory, write, read in (
            ("tallyho", th, [args.th, "commit", th], [args.bench, "--json", th]),
            ("tantivy_py", tv, worker + ["write"], worker + ["read"]),
        ):
            _, writer = child(write, batch)
            report, reader = child(read, request)
            reports[engine] = report
            metrics[engine] = dict(writer=writer, reader=reader, open_ns=report["open_ns"],
                                   segments=report["segments"],
                                   index_bytes=sum(p.stat().st_size for p in directory.rglob("*")
                                                   if p.is_file()))
        rows = validate(reports, expected, limit, size)
        return dict(profile=profile, full_membership=verify, documents=size, tokens=tokens,
                    input_bytes=batch.stat().st_size, repeats=repeats, limit=limit,
                    tantivy_version=reports["tantivy_py"]["version"], engines=metrics, queries=rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("bench")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    parser.add_argument("--tantivy-norms", action="store_true")
    parser.add_argument("--short", type=int, default=10000)
    parser.add_argument("--long", type=int, default=2000)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=101)
    args = parser.parse_args()
    if min(args.short, args.long, args.limit, args.repeats) < 1 or args.repeats > 100000:
        parser.error("sizes and limit must be positive; repeats must be in 1..100000")
    profiles = [("short", args.short, 24), ("long", args.long, 1024)]
    runs = [compare(args, name, 256 if check else size, length, check)
            for check in (True, False) for name, size, length in profiles]
    print(json.dumps(dict(seed=SEED, tantivy_norms=args.tantivy_norms, python=sys.version, tantivy_heap_bytes=HEAP,
                          cases=CASES, runs=runs), indent=2, allow_nan=False))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        action = {"write": build_tv, "read": read_tv}[sys.argv[4]]
        print(json.dumps(action(tantivy, sys.argv[3]), allow_nan=False))
    else:
        main()
