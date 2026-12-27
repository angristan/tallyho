"""Prepare pinned IR collections and check native --relevance reports (stdlib only)."""

import argparse
import collections
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import tarfile
import time
import zipfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def cranfield(raw):
    def records(name):
        text = archive.extractfile(name).read().decode().replace("\r", "")
        for record in re.split(r"^\.I ", text, flags=re.M)[1:]:
            ident, fields = record.split("\n", 1)
            # Retain repeated .W sections; ignore author and bibliography fields.
            parts = re.split(r"^\.([TABW])\n", fields, flags=re.M)
            values = collections.defaultdict(list)
            for key, value in zip(parts[1::2], parts[2::2]):
                values[key].append(value.strip())
            yield ident, "\n".join(values["T"]), "\n".join(values["W"])

    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as archive:
        docs = [dict(id=i, title=t, body=b) for i, t, b in records("cran.all.1400")]
        topics = {str(n): text for n, (_, _, text) in enumerate(records("cran.qry"), 1)}
        grades = {"1": 4, "2": 3, "3": 2, "4": 1, "-1": 0}
        rows = archive.extractfile("cranqrel").read().decode().splitlines()
        labels = [(q, d, grades[g]) for q, d, g in map(str.split, rows)]
    return docs, topics, labels


def beir(raw, dataset, split="test", members=()):
    with zipfile.ZipFile(io.BytesIO(raw) if isinstance(raw, bytes) else raw) as archive:
        if members:
            for name, digest in zip(("corpus.jsonl", "queries.jsonl", "qrels/test.tsv"), members, strict=True):
                with archive.open(f"{dataset}/{name}") as stream:
                    require(hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                            f"wrong SHA256 for {dataset}/{name}")

        def records(name):
            with archive.open(f"{dataset}/{name}.jsonl") as stream:
                yield from map(json.loads, stream)

        def qrels(part):
            rows = archive.read(f"{dataset}/qrels/{part}.tsv").decode().splitlines()
            require(rows[0] == "query-id\tcorpus-id\tscore", "unexpected qrels header")
            return [(q, d, int(g)) for q, d, g in (row.split("\t") for row in rows[1:])]

        docs = [dict(id=r["_id"], title=r["title"], body=r["text"]) for r in records("corpus")]
        queries = {r["_id"]: r["text"] for r in records("queries")}
        labels = qrels(split)
        if split == "dev":
            # NFCorpus reuses one question verbatim under different IDs.
            reserved = {queries[q] for q, _, _ in qrels("test")}
            labels = [r for r in labels if queries[r[0]] not in reserved]
        if dataset == "arguana":
            # Five single-positive topics have no target in this pinned archive.
            ids = {doc["id"] for doc in docs}
            require(len(labels) == len({q for q, _, _ in labels}) == 1406, "unexpected ArguAna topics")
            labels = [r for r in labels if r[1] in ids]
        selected = {q for q, _, _ in labels}
        topics = {q: text for q, text in queries.items() if q in selected}
    return docs, topics, labels


NFCORPUS = "efe5be03f8c5b86a5870102d0599d227c8c6e2484328e68c6522560385671b0b"
SOURCES = {
    "cranfield": (cranfield, "8a1b4594aab4f49cf9227af4c1262c4c52c6a8969d019211736fd9c03963dea9",
                  (1400, 225, 1837, 1612)),
    "scifact": (lambda raw: beir(raw, "scifact"), "536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165",
                (5183, 300, 339, 339)),
    "nfcorpus-dev": (lambda raw: beir(raw, "nfcorpus", "dev"), NFCORPUS, (3633, 323, 11378, 11378)),
    "nfcorpus": (lambda raw: beir(raw, "nfcorpus"), NFCORPUS, (3633, 323, 12334, 12334)),
    "arguana": (lambda raw: beir(raw, "arguana"), "cfdf79adce27a401b3cd3ea267903134dbfab2c6afeb95d7fe5724a00bf7557b",
                (8674, 1401, 1401, 1401)),
    "fiqa": (lambda raw: beir(raw, "fiqa"), "32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02",
             (57638, 648, 1706, 1706)),
    "scidocs": (lambda raw: beir(raw, "scidocs"), "96640201687767c9b1fcc5af7a80b90fb325b37fa25329c2586c25edcfa17ef1",
                (25657, 1000, 29928, 4928)),
}


# The CQADupStack archive is over 5 GB. Pin each selected member so a
# range-fetched copy containing the ZIP directory and one subforum works.
CQA = {
    "cqadupstack-android": (
        "aa1bad1bd193e374da8bf30299487d24059c7555a2d437f33e15b7e071cbae95",
        "bb3bf827bc5d295297ce311ff3e6a3c48b0df4384688c8a3d762993ff3926997",
        "8965c2259e76144f857a36b197f2dedf073e838c5196e6720990ba10251e322b",
        (22998, 699, 1696, 1696)),
    "cqadupstack-webmasters": (
        "b9c00bb5ce58c648442e80f2d05d619b63567bf2cafede2979dba3282446abb5",
        "564199829cfa1c41525817c65ef888d136d626a2b53c6b35f27e008376740833",
        "6b56b9ff5ee60346934d12453dab985648c01ad2b2c67abec1d225e08ecc28de",
        (17405, 506, 1395, 1395)),
}


def collection(name, path):
    if name in CQA:
        counts = CQA[name][3]
        dataset = "cqadupstack/" + name.removeprefix("cqadupstack-")
        docs, topics, labels = beir(path, dataset, members=CQA[name][:3])
        require(not set(topics).intersection(d["id"] for d in docs), "query document in the corpus")
    else:
        parse, digest, counts = SOURCES[name]
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == digest, f"wrong SHA256 for {name}")
        docs, topics, labels = parse(raw)
    ids = {d["id"] for d in docs}
    require(len(ids) == len(docs), "duplicate document")
    require((len(ids), len(topics), len(labels), sum(g > 0 for _, _, g in labels)) == counts,
            "unexpected collection size")
    truth = {q: {} for q in topics}
    for q, d, grade in labels:
        require(d in ids and q in truth and d not in truth[q], f"invalid qrel {q}/{d}")
        truth[q][d] = grade
    require(all(any(row.values()) for row in truth.values()), "topic without positives")
    queries = [dict(id=q, text=text, judgments=[dict(id=d, grade=g) for d, g in truth[q].items()])
               for q, text in topics.items()]
    if name == "nfcorpus-dev":
        for q in queries:
            q["split"] = "dev"
    if name == "arguana":
        for q in queries:
            require(q["id"] not in truth[q["id"]], "self judgment")
            q.update(exclude_self=True, term_limit=256)
    return dict(documents=docs, queries=queries), ids, truth


def metrics(grades, labels):
    def dcg(values):
        return math.fsum(g / math.log2(i + 2) for i, g in enumerate(values[:10]))

    ideal = sorted(labels.values(), reverse=True)
    positives = [i for i, grade in enumerate(grades, 1) if grade > 0]
    return dict(ndcg10=dcg(grades) / dcg(ideal),
                mrr10=next((1 / i for i in positives if i <= 10), 0),
                recall100=len(positives) / sum(g > 0 for g in ideal))


def check_scores(actual, expected, context):
    for key, value in expected.items():
        score = actual[key]
        require(type(score) in (float, int) and math.isclose(score, value, rel_tol=0, abs_tol=1e-10),
                f"{context}: {key} {score} != {value}")


def expected_typo(clean):
    """Swap the first eligible interior pair of the longest eligible UTF-8 token.

    >>> expected_typo(["aaaaaaa", "coffee", "flight"])
    ['aaaaaaa', 'cfofee', 'flight']
    >>> expected_typo(["flight", "猫ab猫"])
    ['flight', '猫ba猫']
    >>> expected_typo(["jet", "aaaa", "猫猫"])
    ['jet', 'aaaa', '猫猫']
    """
    result = clean.copy()
    words = [word.encode("utf-8") for word in clean]
    for i in sorted(range(len(words)), key=lambda i: -len(words[i])):
        word = words[i]
        for j in range(1, len(word) - 2):
            pair = word[j:j + 2]
            if pair.isalpha() and pair.islower() and pair[0] != pair[1]:
                result[i] = (word[:j] + pair[::-1] + word[j + 2:]).decode("utf-8")
                return result
    return result


def verify(report, ids, truth):
    require((report["documents"], report["queries"]) == (len(ids), len(truth)), "wrong counts")
    runs, terms, summary = {}, {}, {}
    for run in report["runs"]:
        mode, variant = run["mode"], run["variant"]
        key = mode, variant
        require(isinstance(mode, str) and mode and variant in ("clean", "typo") and key not in runs,
                f"invalid or duplicate run {key}")
        rows = run["queries"]
        require([r["id"] for r in rows] == list(truth), f"{key}: incomplete or reordered topics")
        runs[key] = rows
        words = [r["terms"] for r in rows]
        require(words == terms.setdefault(variant, words), f"{key}: different inputs across modes")
        scores = []
        for row in rows:
            q = row["id"]
            context = f"{key} query {q}"
            if mode in ("lexical", "fuzzy"):
                require(row["fallback"] == "", context + ": unexpected fallback")
            labels = truth[q]
            require(row["relevant"] == sum(g > 0 for g in labels.values()), context + ": positives")
            ranking = row["ranking"]
            hits = ranking["hits"]
            docs = [h["id"] for h in hits]
            require(len(set(docs)) == len(docs) <= 100 and ids.issuperset(docs), context + ": IDs")
            grades = [labels.get(d, 0) for d in docs]
            require(all(type(h["grade"]) is int and h["grade"] == g for h, g in zip(hits, grades)),
                    context + ": incorrect hit grades")
            scores.append(metrics(grades, labels))
            check_scores(ranking["metrics"], scores[-1], context)
        mean = {k: math.fsum(s[k] for s in scores) / len(scores) for k in scores[0]}
        check_scores(run["mean"], mean, key)
        reasons = collections.Counter(r["fallback"] for r in rows if r.get("fallback"))
        summary.setdefault(mode, {})[variant] = dict(**mean, fallback=dict(reasons))
    require({"lexical", "fuzzy", "typo_search", "spelling"} <= summary.keys(), "missing built-in mode")
    for mode, variants in summary.items():
        require(variants.keys() == {"clean", "typo"}, f"{mode}: missing variant")
    for mode, reasons in (("typo_search", ("", "empty", "limit")), ("spelling", ("", "limit"))):
        for variant in terms:
            for row, baseline in zip(runs[mode, variant], runs["lexical", variant]):
                require(row["fallback"] in reasons, "unexpected fallback")
                if row["fallback"]:
                    require(row["ranking"]["hits"] == baseline["ranking"]["hits"], "incorrect fallback")
    changed = 0
    for q, clean, typo in zip(truth, terms["clean"], terms["typo"]):
        require(isinstance(clean, list) and clean and all(isinstance(t, str) and t for t in clean),
                f"query {q}: invalid clean terms")
        expected = expected_typo(clean)
        require(typo == expected, f"query {q}: incorrect perturbation")
        changed += expected != clean
    require(report["changed"] == changed, "wrong changed count")
    return dict(documents=len(ids), queries=len(truth), changed=changed, modes=summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=[*SOURCES, *CQA])
    parser.add_argument("archive", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--bench", type=Path, help="run a native benchmark executable")
    action.add_argument("--export", type=Path, help="write the verified input for a separate evaluator")
    action.add_argument("--verify", type=Path, help="check a saved JSON report")
    parser.add_argument("--save", type=Path, help="save a new full report from --bench")
    args = parser.parse_args()
    if args.save and not args.bench:
        parser.error("--save requires --bench")
    if args.dataset == "arguana" and not args.export:
        parser.error("ArguAna needs --export and --recall for self exclusion and long queries")
    if args.dataset in ("fiqa", "scidocs", *CQA) and not args.export:
        parser.error("use --export and --recall for collections above the --relevance limits")
    data, ids, truth = collection(args.dataset, args.archive)
    if args.export:
        with args.export.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
        return
    if args.bench:
        batch = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        start = time.monotonic()
        raw = subprocess.check_output([args.bench.resolve(), "--relevance"], input=batch)
        elapsed = time.monotonic() - start
    else:
        raw = args.verify.read_bytes()
    result = verify(json.loads(raw), ids, truth)
    if args.bench:
        result.update(native_seconds=elapsed, input_bytes=len(batch))
    if args.save:
        with args.save.open("xb") as stream:
            stream.write(raw)
    print(json.dumps(dict(dataset=args.dataset, **result), indent=2))


if __name__ == "__main__":
    main()
