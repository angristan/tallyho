"""Check native --passages reports against an exported or encoded input (stdlib only)."""

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ir import require
from recall.report import identifiers, support_plan

MODES = ("lexical", "lexical_evidence", "vector", "hybrid", "weighted", "relative", "rrf6", "evidence")
BASE = {"lexical_evidence": "lexical", "evidence": "rrf6"}


def citations(data):
    """Align exported text with original messages without predicting split points."""
    docs = iter(data["documents"])
    chunks, replies, codes = {}, set(), {}
    for i, source in enumerate(data["sources"]):
        doc = next(docs)
        text = "\n".join(m["text"] for m in source["messages"])
        require(doc["id"] == f"whole:{i}" and doc["body"] == text, "whole document mismatch")
        # The whole-document control stores one unlabelled message.
        codes[source["id"], "whole"] = identifiers(text)
    for i, source in enumerate(data["sources"]):
        key, messages = source["id"], source["messages"]
        require(key not in chunks and messages and len({m["id"] for m in messages}) == len(messages),
                "duplicate source/message or empty source")
        chunks[key] = []
        j = offset = 0
        while j < len(messages):
            doc = next(docs)
            body = doc["body"]
            require(doc["id"] == f"passage:{i}:{len(chunks[key])}" and body, "passage order")
            ids = []
            found = codes[key, len(chunks[key])] = set()
            while body:
                m = messages[j]
                text = m["text"][offset:]
                ids.append(m["id"])
                if m.get("role", "") in ("", "user", "assistant"):
                    found.update(identifiers(text[:len(body)], offset > 0, len(body) < len(text)))
                if len(body) < len(text):
                    require(text.startswith(body), "fragment mismatch")
                    offset += len(body)
                    break
                require(body == text or body.startswith(text + "\n"), "message mismatch")
                if not offset and m.get("role") == "assistant":
                    replies.add((key, m["id"]))
                body = body[len(text) + 1:]
                j, offset = j + 1, 0
            chunks[key].append(ids)
    queries = data["queries"]
    require(next(docs, None) is None and queries and len({q["id"] for q in queries}) == len(queries)
            and all((q["source"], q["message"]) in replies for q in queries), "invalid export or judgments")
    return chunks, codes


def check_hits(hits, chunks, mode, context, types=False, support=False):
    sources = [h["source"] for h in hits]
    require(len(set(sources)) == len(hits) <= 5, context + ": duplicate or excess hits")
    for h in hits:
        key, pos = h["source"], h["ordinal"]
        require(key in chunks, context + ": unknown source")
        parts = chunks[key]
        second = h.get("second")
        for item in (h, second) if second is not None else (h,):
            score, i = item["score"], item["ordinal"]
            require(type(score) in (int, float) and math.isfinite(score), context + ": score")
            require(type(i) is int and 0 <= i < len(parts) and item["messages"] == parts[i],
                    context + ": citation")
        require(second is None or second["ordinal"] != pos, context + ": repeated passage")
        if mode == "vector":
            require((second is not None) == (len(parts) > 1), context + ": vector runner-up")
        if second and mode in ("lexical", "vector"):
            require((-h["score"], pos) < (-second["score"], second["ordinal"]), context + ": pair order")
        neighbors = (parts[pos - 1] if pos else []) + (parts[pos + 1] if pos + 1 < len(parts) else [])
        require(h.get("neighbors", []) == neighbors, context + ": neighbors")
        if "preference_rank" in h:
            require(h.get("promoted") in ("Earlier", "Current", "Support") and type(h["preference_rank"]) is int
                    and h["preference_rank"] in (3, 4)
                    and h["preference_rank"] <= len(parts), context + ": additional citation")
        if "promoted" in h:
            require(mode in BASE and (h["promoted"] in ("Literal", "Earlier", "Current")
                                      or (types and h["promoted"] == "AnswerType")
                                      or (support and h["promoted"] == "Support")), context + ": promotion")
    tail = hits[1:] if hits and hits[0].get("promoted") == "Literal" else hits
    require(tail == sorted(tail, key=lambda h: (-h["score"], h["source"])), context + ": order")


def preference(hits, base, context, query, codes, whole, assistants, support=False, lexical=False):
    """A literal may enter from beyond the visible five. Other sources keep their order.

    >>> base = [dict(source="desk", ordinal=0)]
    >>> fake = dict(source="desk", promoted="Current", messages=["user"])
    >>> preference([fake], base, "test", {"text": "Latest GX-21?"}, {}, False, set(), True)
    Traceback (most recent call last):
    ...
    ValueError: test: expected assistant reply
    """
    original = {h["source"]: h for h in base}
    wanted = identifiers(query["text"])
    order = list(original)
    if hits and hits[0].get("promoted") == "Literal":
        key = hits[0]["source"]
        order = [key] + [k for k in order if k != key]
    require([h["source"] for h in hits] == order[:5], context + ": promotion order")
    for h in hits:
        reason = h.get("promoted")
        if support and not wanted:
            require(reason in (None, "Support"), context + ": unexpected support reason")
        if support and reason in ("Earlier", "Current"):
            require(not whole and any((h["source"], msg) in assistants for msg in h["messages"]),
                    context + ": expected assistant reply")
        if reason in ("AnswerType", "Support"):
            require(not whole and not wanted and (reason == "Support" or "preference_rank" not in h)
                    and any((h["source"], msg) in assistants for msg in h["messages"]),
                    context + ": unexpected reply preference")
        if h.get("promoted") == "Literal":
            found = codes[h["source"], "whole" if whole else h["ordinal"]]
            require(len(wanted) == 1 and wanted <= found, context + ": missing code in citation")
        old = original.get(h["source"])
        if old is None:
            require(len(base) == 5 and h is hits[0] and h.get("promoted") == "Literal"
                    and (-h["score"], h["source"]) > (-base[-1]["score"], base[-1]["source"]),
                    context + ": invalid additional source")
            continue
        require(h["score"] == old["score"], context + ": changed source score")
        if h["ordinal"] == old["ordinal"]:
            require(h == old or (h is hits[0] and old is not base[0] and h == dict(old, promoted="Literal")),
                    context + ": spurious promotion")
        else:
            deeper = "preference_rank" in h
            require(not deeper or len(wanted) != 1, context + ": code restricts preference")
            require("promoted" in h and h.get("second", {}).get("ordinal") == old["ordinal"]
                    and (h["promoted"] == "Literal" or
                         (old.get("second") and ((h["ordinal"] != old["second"]["ordinal"]) == deeper))),
                    context + ": citation swap")
            if lexical and reason == "Support":
                # The runner-up bounds any unreported third or fourth score.
                require(h["second"]["score"] == old["score"] and old["second"]["score"] >= old["score"] * 0.5,
                        context + ": support score")


def quality(samples, whole):
    counts = collections.defaultdict(list)
    for q, hits in samples:
        for i, h in enumerate(hits):
            if h["source"] != q["source"]:
                continue
            counts["parent"].append(i)
            answer = q["message"] in h["messages"]
            if answer:
                counts["answer"].append(i)
            if answer or q["message"] in h.get("second", {}).get("messages", []):
                counts["with_second"].append(i)
            if answer or q["message"] in h.get("neighbors", []):
                counts["with_context"].append(i)
    keys = ("parent",) if whole else ("parent", "answer", "with_second", "with_context")
    return {k: dict(hit1=counts[k].count(0), hit5=len(counts[k])) for k in keys}


def verify(data, chunks, codes, report):
    run = {k: report[k] for k in ("model", "dimensions", "storage", "ef", "fitted")}
    run["questions"] = report.get("questions", False)
    run["support"] = support_plan(report, passages=True)
    require(type(run["questions"]) is bool, "bad question plan")
    if "expanded" in report:
        run["expanded"] = report["expanded"]
        require(type(run["expanded"]) is bool and (run["expanded"] or not run["questions"]),
                "bad evidence plan")
    types = report.get("answer_type", False)
    require(type(types) is bool and not (types and (run["questions"] or run.get("expanded"))),
            "bad answer type preference")
    if "answer_type" in report:
        run["answer_type"] = types
    assistants = {(s["id"], m["id"]) for s in data["sources"] for m in s["messages"]
                  if m.get("role") == "assistant"} if types or run["support"] else set()
    dim = run["dimensions"]
    if dim and not run["fitted"]:
        require(run["model"] == f"{data['model']}/d{dim}" and dim <= data["dimensions"], "model mismatch")
    fingerprint = hashlib.sha256()
    missing = {}
    names = tuple(m["method"] for m in report["whole"]["methods"])
    modes = MODES if dim else MODES[:2]
    legacy = ("lexical", "vector", "hybrid", "weighted") if dim else ("lexical",)
    require(names == modes or (not run["support"] and names == legacy), "method order")
    for layout in ("whole", "passage"):
        whole = layout == "whole"
        parts = {k: [["whole"]] for k in chunks} if whole else chunks
        study = report[layout]
        require(study["documents"] == sum(map(len, parts.values())), "document count")
        methods = {m["method"]: m for m in study["methods"]}
        require(tuple(m["method"] for m in study["methods"]) == names, "inconsistent report layouts")
        run[layout] = {}
        for mode, method in methods.items():
            samples, groups = [], collections.defaultdict(list)
            for i, (q, row) in enumerate(zip(data["queries"], method["queries"], strict=True)):
                context = f"{layout} {mode} query {i}"
                require((q["id"], q["group"]) == (row["id"], row["group"]), context + ": topic order")
                hits = row["hits"]
                dense = mode not in MODES[:2]
                skipped = row["missing_embedding"]
                require(not skipped or (dense and run["fitted"]), context + ": missing embedding")
                require(not row["exact_fallback"] or (dense and run["ef"]), context + ": fallback")
                if dense:
                    require(missing.setdefault(i, skipped) == skipped, context + ": inconsistent projection")
                    if not skipped or mode == "vector":
                        require(len(hits) == (0 if skipped else min(5, len(parts))), context + ": dense page")
                    else:
                        fallback = "lexical_evidence" if mode == "evidence" else "lexical"
                        require(hits == methods[fallback]["queries"][i]["hits"], context + ": lexical fallback")
                check_hits(hits, parts, mode, context, types, run["support"])
                if report.get("expanded") is False:
                    require(all("preference_rank" not in h for h in hits), context + ": unexpected deep preference")
                if mode in BASE:
                    base = methods[BASE[mode]]["queries"][i]
                    require(row["exact_fallback"] == base["exact_fallback"], context + ": changed fallback")
                    preference(hits, base["hits"], context, q, codes, whole, assistants,
                               run["support"], mode == "lexical_evidence" or skipped)
                samples.append((q, hits))
                groups[q["group"]].append((q, hits))
                fingerprint.update(json.dumps([layout, mode, q["id"], hits], sort_keys=True,
                                              separators=(",", ":")).encode())
            scores = quality(samples, whole)
            require(all(method[k] == v for k, v in scores.items()), f"{layout} {mode}: counts")
            run[layout][mode] = dict(**scores, groups={k: dict(queries=len(g), **quality(g, whole))
                                                       for k, g in groups.items()})
    return dict(**run, missing_projections=sum(missing.values()), ranking_sha256=fingerprint.hexdigest())


def summarize(path, reports, reference_th=None):
    raw = path.read_bytes()
    data = json.loads(raw)
    chunks, codes = citations(data)
    digest = hashlib.sha256(raw).hexdigest()
    runs = []
    for path in reports:
        report = json.loads(path.read_bytes())
        current = any(m["method"] in BASE for m in report["whole"]["methods"])
        if current or report.get("support") or "input_sha256" in report:
            require(report.get("input_sha256") == digest, f"{path}: mismatched input bytes")
        run = verify(data, chunks, codes, report)
        if reference_th is not None:
            from recall.passage_scores import audit
            run["oracle"] = audit(data, report, reference_th, codes)
        runs.append(run)
    return dict(input_sha256=digest, queries=len(data["queries"]), runs=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-th", type=Path, help="check lexical-only or full-width F32 scores with a trusted CLI")
    parser.add_argument("fixture", type=Path)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    reference = args.reference_th.resolve(strict=True) if args.reference_th else None
    print(json.dumps(summarize(args.fixture, args.reports, reference), indent=2, allow_nan=False))
