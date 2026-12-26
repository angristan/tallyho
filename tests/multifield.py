"""Optional synthetic ticket replay. See native-tantivy/README.md."""

import argparse
import importlib.util
import json
import math
from pathlib import Path
import random
import tempfile

spec = importlib.util.spec_from_file_location("driver", Path(__file__).with_name("tantivy.py"))
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)


def field(name, value):
    return dict(name=name, value=value)


def workload(size, limit):
    title = dict(field="title", kind="term", text="deploy")
    body = dict(field="body", kind="term", text="timeout")
    phrase = dict(field="body", kind="phrase", text="database migration")
    tags = [field("repo", "db"), field("owner", "a")]
    window = [dict(name="stamp", low=size // 2, high=size - 1)]

    def query(*clauses, **filters):
        return dict(clauses=clauses, limit=limit, tantivy_norms=True, **filters)

    return dict(title=query(title), body=query(body), phrase=query(phrase),
                cross_or=query(title, body), tags=query(tags=tags), stamp=query(ranges=window),
                combined=query(title, body, tags=tags, ranges=window))


def generate(path, size, batch, cases):
    rng = random.Random(driver.SEED)
    vocab = "update review cache worker retry queue release test server client job patch".split()
    expected = {name: driver.Members(size) for name in cases}
    with path.open("w") as stream:
        for i in range(size):
            title = rng.choices(vocab, k=rng.randint(2, 8))
            body = rng.choices(vocab, k=rng.randint(12, 96))
            if i % 5 == 0:
                title.append("deploy")
            if i % 7 == 0:
                body.extend(["timeout"] * rng.randint(1, 3))
            if i % 11 == 0:
                body.extend(["database", "migration"])
            elif i % 3 == 0:
                body.extend(["migration", "database"])
            body.append(f"ticket{i}")
            repo = ("db", "api", "web", "db-test")[i % 4]
            owner = "a" if i % 3 else "b"
            text = {"title": " ".join(title), "body": " ".join(body)}
            tags = [field("repo", repo), field("owner", owner)]
            for name, q in cases.items():
                if q["clauses"] and not any(f" {c['text']} " in f" {text[c['field']]} "
                                            for c in q["clauses"]):
                    continue
                if all(t in tags for t in q.get("tags", [])) and all(
                        w["low"] <= i <= w["high"] for w in q.get("ranges", [])):
                    expected[name].bits[i] = 1
            doc = dict(id=f"d{i:08d}", text=[field(k, v) for k, v in text.items()],
                       tags=tags, numbers=[field("stamp", i)])
            stream.write("," if i % batch else '{"documents":[')
            stream.write(json.dumps(doc, separators=(",", ":")))
            if (i + 1) % batch == 0 or i + 1 == size:
                stream.write("]}\n")
    return expected


def check_scores(engine, name, query, scores):
    if query["clauses"]:
        if any(score <= 0 for score in scores.values()):
            raise ValueError(f"{engine} {name}: nonpositive text score")
    elif any(scores.values()):
        raise ValueError(f"{engine} {name}: nonzero filter score")


def check_pages(args, root, reports, cases, rows, expected):
    def rescore(engine, query, ids):
        path = root / "rescore"
        path.write_text(json.dumps(dict(query, allowed_ids=ids, limit=len(ids))))
        command = [args.th, "search"] if engine == "tallyho" else [args.native, "score"]
        result, _ = driver.child([*command, root / engine], path)
        scores = {h["id"]: h["score"] for h in result["hits"]}
        if (sorted(scores) != ids or len(result["hits"]) != len(ids)
                or not all(map(math.isfinite, scores.values()))):
            raise ValueError(f"{engine}: missing or invalid rescore")
        return scores

    clauses = {}
    for i, (name, query) in enumerate(cases.items()):
        pages = {}
        for engine, report in reports.items():
            exact, top = (report[m][i]["hits"] for m in ("exact", "top_k"))
            scores = {h["id"]: h["score"] for h in exact}
            if scores != {h["id"]: h["score"] for h in top}:
                raise ValueError(f"{engine} {name}: collectors disagree")
            check_scores(engine, name, query, scores)
            if engine == "tallyho":
                if list(scores) != sorted(scores, key=lambda k: (-scores[k], k)):
                    raise ValueError(f"tallyho {name}: invalid tie order")
                if not query["clauses"]:
                    start = 0
                    for key in scores:
                        match = expected[name].bits.index(1, start)
                        if key != f"d{match:08d}":
                            raise ValueError(f"tallyho {name}: skipped earlier filter hit")
                        start = match + 1
            if name == "cross_or" and len(scores) == rows[name]["matches"]:
                title, body = clauses["title"][engine], clauses["body"][engine]
                for key, score in scores.items():
                    total = title.get(key, 0) + body.get(key, 0)
                    if not math.isclose(score, total, rel_tol=2e-5, abs_tol=1e-6):
                        raise ValueError(f"{engine} {name}: wrong clause sum for {key}")
            if name == "combined" and scores:
                if rescore(engine, cases["cross_or"], sorted(scores)) != scores:
                    raise ValueError(f"{engine}: filters changed text scores")
            pages[engine] = scores
        if name in ("title", "body"):
            clauses[name] = pages
        a, b = pages.values()
        ids = sorted(a.keys() | b.keys())
        different = a.keys() ^ b.keys()
        if not different:
            continue
        audit = {}
        scores = []
        for engine, page in pages.items():
            actual = rescore(engine, query, ids)
            check_scores(engine, name, query, actual)
            cutoff = min(page.values())
            last = next(reversed(page))
            if (any(actual[k] != v for k, v in page.items())
                    or any(actual[k] > cutoff or (engine == "tallyho" and actual[k] == cutoff and k < last)
                           for k in actual.keys() - page.keys())):
                raise ValueError(f"{engine} {name}: invalid rescore or skipped better hit")
            audit[engine] = dict(cutoff=cutoff, tied_ids=sum(actual[k] == cutoff for k in different))
            scores.append(actual)
        rows[name]["cutoff_audit"] = dict(checked=len(ids), differing_ids=len(different),
            all_tied=all(x["tied_ids"] == len(different) for x in audit.values()),
            max_abs_score_delta=max(abs(scores[0][k] - scores[1][k]) for k in ids), **audit)


def replay(args, root):
    cases = workload(args.size, args.limit)
    batch, request = root / "batch", root / "request"
    expected = generate(batch, args.size, args.batch_size, cases)
    request.write_text(json.dumps(dict(queries=list(cases.values()), repeats=args.repeats)))
    reports, metrics = {}, {}
    batches = math.ceil(args.size / args.batch_size)
    for engine, binary, write, read in (("tallyho", args.bench, "--stream", "--json"),
                                        ("tantivy_rs", args.native, "multi-stream", "multi-read")):
        directory = root / engine
        directory.mkdir()
        receipt, writer = driver.child([binary, write, directory], batch)
        if (receipt["documents"] != args.size or receipt["batches"] != batches
                or (engine == "tantivy_rs" and receipt["commits"] != batches)):
            raise ValueError(f"{engine}: incomplete ingest")
        report, reader = driver.child([binary, read, directory], request)
        reports[engine] = report
        metrics[engine] = dict(writer=writer, reader=reader, receipt=receipt, open_ns=report["open_ns"],
                               segments=report["segments"], index_bytes=sum(
                                   p.stat().st_size for p in directory.rglob("*") if p.is_file()))
    driver.CASES = cases
    rows = driver.validate(reports, expected, args.limit, args.size, "tantivy_rs")
    check_pages(args, root, reports, cases, rows, expected)
    return dict(seed=driver.SEED, documents=args.size, batch_size=args.batch_size, repeats=args.repeats,
                input_bytes=batch.stat().st_size, tantivy_version=reports["tantivy_rs"]["version"],
                cases=cases, engines=metrics, queries=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("bench")
    parser.add_argument("--native", required=True)
    parser.add_argument("--size", type=int, default=100000)
    parser.add_argument("--batch-size", type=int, default=10000)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=21)
    args = parser.parse_args()
    if not (1 <= args.size <= 100_000_000 and 1 <= args.batch_size <= 10000
            and 1 <= args.limit <= 1000 and 1 <= args.repeats <= 100000):
        parser.error("expected size 1..100000000, batch-size 1..10000, limit 1..1000, repeats 1..100000")
    with tempfile.TemporaryDirectory() as work:
        print(json.dumps(replay(args, Path(work)), indent=2, allow_nan=False))
