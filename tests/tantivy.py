"""Persistent search comparison. See docs/benchmarks/methods/search.md for the isolated invocation."""

import argparse
import json
import math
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


class Members:
    """Keep the streamed oracle to one byte per document per query."""

    def __init__(self, size):
        self.bits = bytearray(size)

    def __len__(self):
        return self.bits.count(1)

    def issuperset(self, ids):
        for key in ids:
            if len(key) != 9 or key[0] != "d" or not key[1:].isascii() or not key[1:].isdigit():
                return False
            i = int(key[1:])
            if i >= len(self.bits) or not self.bits[i]:
                return False
        return True


def corpus(path, size, length, batch_size=0):
    rng = random.Random(SEED)
    vocab = [f"w{i}" for i in range(16384)]
    weights = [(i + 1) ** -1.12 for i in range(len(vocab))]
    for i in range(1, len(weights)):
        weights[i] += weights[i - 1]
    expected = {name: Members(size) if batch_size else set() for name in CASES}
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
                if match and batch_size:
                    expected[name].bits[i] = 1
                elif match:
                    expected[name].add(key)
            if batch_size and i and i % batch_size == 0:
                stream.write(']}\n{"documents":[')
            elif i:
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
      usage.ru_utime, usage.ru_stime, usage.ru_minflt, usage.ru_majflt)
"""


def child(command, source):
    with source.open("rb") as stdin, tempfile.TemporaryFile() as stdout:
        fd = stdout.fileno()
        metrics = subprocess.check_output(
            [sys.executable, "-ISB", "-c", LAUNCH, str(fd), *command],
            stdin=stdin, pass_fds=(fd,))
        code, elapsed, rss, user, system, minor, major = metrics.split()
        status = int(code)
        if status:
            raise subprocess.CalledProcessError(status, command)
        stdout.seek(0)
        data = json.load(stdout)
    return data, dict(wall_ns=int(elapsed), peak_rss_kib=int(rss),
                      user_s=float(user), system_s=float(system),
                      minor_faults=int(minor), major_faults=int(major))


def reader_profiles(command, source, queries, baseline, trials):
    """Measure resident pages touched by opening and individual queries separately."""
    profiles = {}
    for name in ("open", "rare_term", "dense_or", "dense_phrase"):
        slots = [] if name == "open" else [list(CASES).index(name)]
        source.write_text(json.dumps(dict(queries=[queries[i] for i in slots], repeats=1)))
        samples = profiles[name] = []
        for _ in range(trials):
            report, usage = child(command, source)
            for key in ("documents", "segments"):
                if report[key] != baseline[key]:
                    raise ValueError(f"{name}: unstable {key}")
            for mode in ("exact", "top_k"):
                if len(report[mode]) != len(slots):
                    raise ValueError(f"{name}: wrong {mode} result count")
                for i, current in zip(slots, report[mode], strict=True):
                    previous = baseline[mode][i]
                    if current["hits"] != previous["hits"] or current.get("total") != previous.get("total"):
                        raise ValueError(f"{name}: changed {mode} ranking on reopen")
            samples.append(dict(open_ns=report["open_ns"], **usage))
    return profiles


def validate(reports, expected, limit, size, reference="tantivy_py"):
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
        a, b = rankings["tallyho"], rankings[reference]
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


def audit_cutoffs(args, th, tv, queries, reports, rows, path):
    """Re-score both pages' IDs in both engines when their top-k sets disagree."""
    for i, (name, row) in enumerate(rows.items()):
        pages = [reports[e]["exact"][i]["hits"] for e in ("tallyho", "tantivy_rs")]
        a, b = [{hit["id"] for hit in page} for page in pages]
        if a == b:
            continue
        ids = sorted(a | b)
        if len(ids) > 10_000:
            raise ValueError(f"{name}: more than 10,000 rescore IDs")
        path.write_text(json.dumps(dict(queries[i], limit=len(ids), allowed_ids=ids)))
        audit = {}
        scores = []
        commands = ([args.th, "search", th], [args.native, "score", tv])
        for label, page, command in zip(("tallyho", "tantivy_rs"), pages, commands, strict=True):
            rerun, _ = child(command, path)
            actual = {hit["id"]: hit["score"] for hit in rerun["hits"]}
            if len(actual) != len(ids) or set(actual) != set(ids) or not all(map(math.isfinite, actual.values())):
                raise ValueError(f"{name}: missing or invalid {label} score")
            for hit in page:
                if actual[hit["id"]] != hit["score"]:
                    raise ValueError(f"{name}: {label} rescore changed")
            cutoff = page[-1]["score"]
            ties = sum(actual[key] == cutoff for key in a ^ b)
            audit[label] = dict(cutoff=cutoff, tied_ids=ties)
            scores.append(actual)
        x, y = scores
        row["cutoff_audit"] = dict(checked=len(ids), differing_ids=len(a ^ b),
                                   all_tied=all(v["tied_ids"] == len(a ^ b) for v in audit.values()),
                                   max_abs_score_delta=max(abs(x[k] - y[k]) for k in ids), **audit)


def store_checks(args, th, tv, source):
    results = {}
    for seed, mode in [(0, "sequential"), (SEED, "random")]:
        cmd = [args.bench, "--store", mode, th, str(args.gets), "1"]
        if seed:
            cmd.append(str(seed))
        ours, _ = child(cmd, source)
        theirs, _ = child([args.native, "get", tv, str(args.gets), str(seed)], source)
        for key in ("mode", "count", "documents", "seed", "digest"):
            if ours[key] != theirs[key]:
                raise ValueError(f"{mode}: disagreed on {key}")
        results[mode] = dict(tallyho=ours, tantivy_rs=theirs)
    return results


def compare(args, profile, size, length, verify):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        batch, request = root / "batch", root / "request"
        expected, tokens = corpus(batch, size, length, args.batch_size)
        limit = size if verify else args.limit
        repeats = 1 if verify else args.repeats
        queries = [dict(limit=limit, tantivy_norms=args.tantivy_norms, clauses=[dict(field="body", kind=kind, text=t)
                                              for t in terms])
                   for kind, terms in CASES.values()]
        request.write_text(json.dumps(dict(queries=queries, repeats=repeats)))
        th, tv = root / "th", root / "tv"
        th.mkdir()
        tv.mkdir()
        if args.native:
            reference = "tantivy_rs"
            build_reference = [args.native, "stream" if args.batch_size else "build", tv]
            read_reference = [args.native, "read", tv]
        else:
            reference = "tantivy_py"
            worker = [sys.executable, "-ISB", __file__, "--worker", args.binding, str(tv)]
            build_reference = worker + ["write"]
            read_reference = worker + ["read"]
        build = [args.bench, "--stream", th] if args.batch_size else [args.th, "commit", th]
        reports, metrics = {}, {}
        for engine, directory, write, read in (
            ("tallyho", th, build, [args.bench, "--json", th]),
            (reference, tv, build_reference, read_reference),
        ):
            receipt, writer = child(write, batch)
            if args.batch_size:
                batches = math.ceil(size / args.batch_size)
                if receipt["documents"] != size or receipt["batches"] != batches:
                    raise ValueError(f"{engine}: incomplete ingest")
                if engine == reference and receipt["commits"] != batches:
                    raise ValueError(f"{engine}: wrong publication count")
                writer["receipt"] = receipt
            report, reader = child(read, request)
            reports[engine] = report
            metrics[engine] = dict(writer=writer, reader=reader, open_ns=report["open_ns"],
                                   segments=report["segments"],
                                   index_bytes=sum(p.stat().st_size for p in directory.rglob("*")
                                                   if p.is_file()))
            if not verify and args.reader_profiles:
                metrics[engine]["reader_profiles"] = reader_profiles(
                    read, root / "profile-request", queries, report, args.reader_profiles)
        rows = validate(reports, expected, limit, size, reference)
        if args.native:
            audit_cutoffs(args, th, tv, queries, reports, rows, root / "rescore.json")
        extra = {}
        if not verify and args.gets:
            extra["gets"] = store_checks(args, th, tv, request)
        if not verify and args.compact:
            before, verify_before = child([args.th, "verify", th], request)
            _, compact = child([args.th, "compact", th], request)
            after, verify_after = child([args.th, "verify", th], request)
            fresh, reader = child([args.bench, "--json", th], request)
            if before["documents"] != size or after["documents"] != size:
                raise ValueError("compaction changed document count")
            for mode in ("exact", "top_k"):
                for a, b in zip(reports["tallyho"][mode], fresh[mode], strict=True):
                    if a["hits"] != b["hits"] or a.get("total") != b.get("total"):
                        raise ValueError("compaction changed rankings")
            extra["compaction"] = dict(before=before, after=after, verify_before=verify_before,
                                       index_bytes=sum(p.stat().st_size for p in th.rglob("*") if p.is_file()),
                                       verify_after=verify_after, writer=compact, reader=reader,
                                       open_ns=fresh["open_ns"], p50_ns=[x["p50_ns"] for x in fresh["exact"]])
        return dict(profile=profile, full_membership=verify, documents=size, tokens=tokens,
                    input_bytes=batch.stat().st_size, repeats=repeats, limit=limit,
                    tantivy_version=reports[reference]["version"], engines=metrics, queries=rows, **extra)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("bench")
    reference = parser.add_mutually_exclusive_group(required=True)
    reference.add_argument("--binding", help="trusted site-packages directory")
    reference.add_argument("--native", help="release build of tests/native-tantivy")
    parser.add_argument("--batch-size", type=int, default=0, help="stream batches of this many documents")
    parser.add_argument("--gets", type=int, default=0, help="also check random and sequential ID lookups")
    parser.add_argument("--compact", action="store_true", help="verify the Tallyho rewrite and rerun queries")
    parser.add_argument("--reader-profiles", type=int, default=0,
                        help="additional fresh processes per open-only and single-query memory profile")
    parser.add_argument("--tantivy-norms", action="store_true")
    parser.add_argument("--short", type=int, default=10000)
    parser.add_argument("--long", type=int, default=2000)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=101)
    args = parser.parse_args()
    if min(args.short, args.long, args.limit, args.repeats) < 1 or args.repeats > 100000:
        parser.error("sizes and limit must be positive; repeats must be in 1..100000")
    if not 0 <= args.gets <= 1_000_000 or args.batch_size < 0:
        parser.error("gets must be in 0..1000000 and batch-size must be nonnegative")
    if not 0 <= args.reader_profiles <= 100:
        parser.error("reader-profiles must be in 0..100")
    if (args.batch_size or args.gets) and not args.native:
        parser.error("batch-size and gets require --native")
    if max(args.short, args.long) > 100_000_000:
        parser.error("fixture IDs have eight decimal digits")
    profiles = [("short", args.short, 24), ("long", args.long, 1024)]
    runs = [compare(args, name, 256 if check else size, length, check)
            for check in (True, False) for name, size, length in profiles]
    print(json.dumps(dict(seed=SEED, tantivy_norms=args.tantivy_norms, python=sys.version, tantivy_heap_bytes=HEAP,
                          batch_size=args.batch_size, cases=CASES, runs=runs), indent=2, allow_nan=False))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        action = {"write": build_tv, "read": read_tv}[sys.argv[4]]
        print(json.dumps(action(tantivy, sys.argv[3]), allow_nan=False))
    else:
        main()
