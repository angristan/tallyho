"""Recompute native --recall scores, check filters and evaluate abstention. Stdlib only."""

import argparse
import collections
import hashlib
import heapq
import json
import math
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ir import check_scores, metrics, require

MODES = ("lexical", "vector", "hybrid", "weighted", "relative", "rrf6", "evidence", "first")
LEGACY = ("lexical", "vector", "hybrid", "weighted", "first")


def report_modes(report):
    """The presence of even one new field requires the complete format.

    >>> report_modes({"queries": [{}]}) == LEGACY
    True
    >>> report_modes({"queries": [{}], "support": True})
    Traceback (most recent call last):
    ...
    ValueError: incomplete fusion report
    >>> report_modes({"queries": [{"rrf6_ns": 10}]})
    Traceback (most recent call last):
    ...
    ValueError: incomplete fusion report
    """
    new = set(MODES) - set(LEGACY)
    fields = new | {m + "_ns" for m in new}
    markers = fields | {"promoted", "evidence_skipped", "answer"}
    rows = report["queries"]
    if not report.get("support") and markers.isdisjoint(report) and all(markers.isdisjoint(r) for r in rows):
        return LEGACY
    require(new <= report.keys() and all(fields <= r.keys() for r in rows), "incomplete fusion report")
    return MODES


def quality(samples, mode):
    scores = []
    for _, truth, orders, _ in samples:
        if not truth:
            continue
        grades = [truth.get(key, 0) for key in orders[mode]]
        rank = next((i for i, g in enumerate(grades[:5], 1) if g), 0)
        scores.append(dict(hit1=int(rank == 1), hit5=int(rank != 0), mrr5=1 / rank if rank else 0,
                           **metrics(grades, truth)))
    return {k: (sum(s[k] for s in scores) if k.startswith("hit") else
                math.fsum(s[k] for s in scores) / len(scores) if scores else 0)
            for k in ("hit1", "hit5", "mrr5", "ndcg10", "recall100")}


def gate(samples, mode):
    """Only the score and gap rules fit a cutoff, using development errors.

    A tied correct result must abstain. A larger test error must not
    change the cutoff, and a wrong answer differs from a wrong source.

    >>> def example(split, truth, score):
    ...     hits = [{"id": "a", "score": score}, {"id": "b", "score": 0.0}]
    ...     return {"split": split}, truth, {}, hits
    >>> dev = [example("dev", {}, 0.5), example("dev", {"a": 1}, 0.95)]
    >>> test = [example("test", t, x) for t, x in [({"a": 1}, 0.5), ({"a": 1}, 0.6), ({"b": 1}, 0.9), ({}, 0.8)]]
    >>> gate(dev + test, "score")
    {'strictly_above': 0.5, 'returned': 3, 'correct': 1, 'wrong_target': 1, 'unanswered_false_positives': 1}
    >>> gate(dev + test, "gap") == gate(dev + test, "score")
    True
    >>> gate(dev[1:] + test, "score") is None
    True
    """
    margin = mode == "gap"

    def classify(sample):
        _, truth, orders, hits = sample
        if not hits or margin and len(hits) < 2:
            return None, False
        if mode == "agreement" and orders["lexical"][:1] != orders["vector"][:1]:
            return None, False
        score = hits[0]["score"]
        if margin:
            score -= hits[1]["score"]
        return score, bool(truth.get(hits[0]["id"], 0))

    floor = None
    if mode in ("score", "gap"):
        errors = []
        for sample in samples:
            if sample[0]["split"] == "dev":
                score, ok = classify(sample)
                if score is not None and not ok:
                    errors.append(score)
        if not errors:
            return None
        floor = max(errors)
    accepted = []
    for sample in samples:
        if sample[0]["split"] == "test":
            score, ok = classify(sample)
            if score is not None and (floor is None or score > floor):
                accepted.append((bool(sample[1]), ok))
    return dict(strictly_above=floor, returned=len(accepted), correct=sum(ok for _, ok in accepted),
                wrong_target=sum(pos and not ok for pos, ok in accepted),
                unanswered_false_positives=sum(not pos for pos, _ in accepted))


def matches_tag(values, choices, substring):
    if substring:
        return any(choice in value for choice in choices for value in values)
    return not values.isdisjoint(choices)


def eligible(q, doc, app):
    """Any included value suffices, but a veto on any value rejects the row.

    >>> q = {"lexical": {"tag_filters": [{"name": "dir", "include": ["api", "web"],
    ...                                  "exclude": ["tmp"], "substring": True}],
    ...                  "ranges": [{"name": "n", "low": 1, "high": 2, "exclude": True}]}}
    >>> app = {"tags": [{"name": "dir", "value": "/web"}]}
    >>> eligible(q, {}, app), eligible(q, {}, {})
    (True, False)
    >>> eligible(q, {}, dict(app, numbers=[{"name": "n", "value": 2}, {"name": "n", "value": 3}]))
    False
    >>> app["tags"].append({"name": "dir", "value": "/tmp"})
    >>> eligible(q, {}, app)
    False
    """
    if q.get("exclude_self") and doc["id"] == q["id"]:
        return False
    if doc.get("scope", "") != q.get("scope", ""):
        return False
    lexical = q.get("lexical") or {}
    allowed = lexical.get("allowed_ids")
    if allowed is not None and doc["id"] not in allowed:
        return False
    if app is None:
        return q.get("lexical") is None
    tags = collections.defaultdict(set)
    for tag in app.get("tags", []):
        tags[tag["name"]].add(tag["value"])
    if any(f["value"] not in tags[f["name"]] for f in lexical.get("tags", [])):
        return False
    for f in lexical.get("tag_filters", []):
        values = tags[f["name"]]
        substring = f.get("substring", False)
        if matches_tag(values, f.get("exclude", []), substring):
            return False
        if f.get("include") and not matches_tag(values, f["include"], substring):
            return False
    for f in lexical.get("ranges", []):
        found = any(x["name"] == f["name"] and f["low"] <= x["value"] <= f["high"]
                    for x in app.get("numbers", []))
        if found == bool(f.get("exclude")):
            return False
    return True


def check_row(row, query, docs, app, modes, fallback=False, terms=False, types=False, support=False):
    context = f"query {query['id']}"
    require(row["id"] == query["id"], context + ": missing or reordered topic")
    labels = query["judgments"]
    truth = {j["id"]: j["grade"] for j in labels}
    require(len(truth) == len(labels) and all(type(g) is int and 0 <= g <= 255 for g in truth.values())
            and (not truth or max(truth.values())), context + ": invalid labels")
    lexical = [h["id"] for h in row["lexical"]]
    v = [h["id"] for h in row["vector"]]
    tie = [h["id"] for h in row.get("by_id", row["lexical"])]
    orders = dict(lexical=lexical, by_id=tie, vector=v,
                  **{k: row[k] for k in modes[2:]})
    for mode, ids in dict(orders, judgments=list(truth)).items():
        require(len(set(ids)) == len(ids) and (mode == "judgments" or len(ids) <= 100), context + ": duplicates/size")
        require(all(k in docs and eligible(query, docs[k], app.get(k)) for k in ids), context + ": scope violation")
    for kind in ("lexical", "vector"):
        scores = [h["score"] for h in row[kind]]
        require(all(type(x) in (int, float) and math.isfinite(x) and (kind != "vector" or -1 <= x <= 1) for x in scores)
                and scores == sorted(scores, reverse=True), context + ": bad score order")
    require(v == [h["id"] for h in sorted(row["vector"], key=lambda h: (-h["score"], h["id"]))],
            context + ": vector ties")
    # Different winners at rank 100 must tie on score and be ordered correctly
    # in the union, even if neither window contains every document in that tie.
    pool = {h["id"]: h["score"] for h in row["lexical"]}
    stamp = (query.get("lexical") or {}).get("tie_break", "")
    require(not stamp or not lexical or "by_id" in row, context + ": missing ID tie control")
    for h in row.get("by_id", []):
        require(pool.setdefault(h["id"], h["score"]) == h["score"], context + ": changed tie score")
    require(len(lexical) == len(tie) and (len(lexical) == 100 or len(pool) == len(lexical))
            and tie == sorted(pool, key=lambda k: (-pool[k], k))[:100], context + ": ID tie order")
    if stamp:
        def recency(k):
            number = next((f["value"] for f in app[k].get("numbers", []) if f["name"] == stamp), None)
            return -pool[k], number is None, -(number or 0), k

        require(lexical == sorted(pool, key=recency)[:100], context + ": application tie order")
    else:
        require(lexical == tie, context + ": unexpected tie change")
    for mode, constant, weight in (("hybrid", 60, 1), ("weighted", 1, 2), ("rrf6", 1, 6)):
        if mode not in modes:
            continue
        scores = collections.Counter()
        for branch, w in ((tie, 1), (v, weight)):
            for rank, key in enumerate(branch, 1):
                scores[key] += w / (constant + rank)
        require(orders[mode] == sorted(scores, key=lambda k: (-scores[k], k))[:100], context + ": " + mode)
    if "relative" in modes:
        check_fusion(row, orders, query, docs, app, context, fallback, terms, types, support)
    require(orders["first"] == list(dict.fromkeys(lexical[:1] + v + lexical))[:100], context + ": first keyword")
    if query.get("lexical") is not None:
        code = re.fullmatch(r"(?=.*[0-9])(?=.*[a-zA-Z])[a-zA-Z0-9]+", query["text"])
        orders["routed"] = orders["first"] if code or not v else v
    return query, truth, orders, row["vector"]


def identifiers(text, cut_left=False, cut_right=False):
    """Keep complete ASCII codes, including punctuation connecting two runs.

    >>> sorted(identifiers("éAB-2 AB-2 AB-2/X AB2. AB2é 33a"))
    ['AB-2', 'AB-2/X', 'AB2']
    >>> identifiers("a.HE1Z AB_2 C3:/", True, True)
    {'AB_2'}
    >>> sorted(identifiers("NX/17+ NX/17++ C++20 NX/17+é NX/17+/B."))
    ['C++20', 'NX/17+', 'NX/17++', 'NX/17+/B']
    """
    if cut_left:
        text = re.sub(r"^[\w.:/+-]+", "", text)
    if cut_right:
        text = re.sub(r"[\w.:/+-]+\Z", "", text)
    runs = re.findall(r"[^\W_](?:[^\W_]|\+|[._:/-](?=[^\W_]))*", text)
    return {s for s in runs if s.isascii() and 3 <= len(s) <= 64
            and s[0].isalpha() and any(c.isdigit() for c in s)}


def check_fusion(row, orders, query, docs, app, context, fallback=False, terms=False, types=False, support=False):
    scores = collections.Counter()
    for hits, weight in ((row.get("by_id", row["lexical"]), 1), (row["vector"], 4)):
        if hits:
            low, high = hits[-1]["score"], hits[0]["score"]
            for h in hits:
                scores[h["id"]] += weight * ((h["score"] - low) / (high - low) if high > low else 1)
    require(orders["relative"] == sorted(scores, key=lambda k: (-scores[k], k))[:100], context + ": relative")
    # A preference may move just one candidate to the head before truncation.
    # Even a lexical-only code at rank 8 can be outside the fused top 100.
    base = orders["rrf6"]
    pool = orders["by_id"][:8] + orders["vector"][:8]

    def field(key):
        doc = docs[key]
        return doc["body"] if app else doc["title"] + "\n" + doc["body"]

    if "evidence_skipped" in row:
        blank = not query["text"].strip()
        require((row["projected"] or fallback) and "promoted" not in row and row["evidence_ns"] == 0
                and row["evidence_skipped"] == ("blank" if blank else "limit")
                and (blank or any(len(field(k).encode()) > 65536 for k in pool + base[:2])), context + ": skip")
    if "promoted" in row:
        require((row["projected"] or fallback) and row["promoted"] in ("Literal", "Earlier", "Current")
                and orders["evidence"] and base, context + ": reason")
        key = orders["evidence"][0]
        if row["promoted"] == "Literal":
            # Independently check the entire connected token in both strings.
            codes = identifiers(query["text"])
            require(len(codes) == 1 and not codes.isdisjoint(identifiers(field(key))), context + ": code")
        else:
            pool = base[1:2]
        require(key in pool and key != base[0], context + ": promotion candidate")
        base = [key] + [k for k in base if k != key]
    require(orders["evidence"] == base[:100], context + ": promotion order")
    if "answer" in row:
        check_answer(row, query["text"], field(base[0]) if base else "", context, terms or not row["projected"], types, support)


def check_answer(row, question, text, context, terms=False, types=False, support=False):
    """Check observable constraints in native decision order. Status and value
    recognition stay native: a matching status can waive the rank-one gap.

    >>> row = dict(evidence=["b", "a"], answer="Show",
    ...            vector=[dict(id="a", score=.9), dict(id="b", score=.85)])
    >>> check_answer(row, "AB2", "AB2", "example")
    Traceback (most recent call last):
    ...
    ValueError: example: inconsistent answer
    >>> check_answer(dict(row, promoted="Literal"), "AB2", "AB2", "example")
    >>> clear = dict(row, evidence=["a", "b"], answer="Weak")
    >>> check_answer(clear, "Bicycle color?", "Blue curtain.", "example", support=True)
    >>> check_answer(clear, "Bicycle color?", "Blue curtain.", "example")
    Traceback (most recent call last):
    ...
    ValueError: example: inconsistent answer
    >>> check_answer(dict(row, evidence=["a", "b"], answer="Ambiguous"), "123", "456", "example")
    Traceback (most recent call last):
    ...
    ValueError: example: inconsistent answer
    """
    decision = row["answer"]
    error = context + ": inconsistent answer"
    require(isinstance(decision, str) and bool(question.strip()), error)
    if not row["evidence"]:
        return require(decision == "NoMatch", error)
    codes = identifiers(question)
    if len(codes) > 1:
        return require(decision == "Ambiguous", error)
    key = row["evidence"][0]
    hits = row.get("by_id", row.get("lexical", [])) if terms else row["vector"]
    rank = next((i for i, h in enumerate(hits, 1) if h["id"] == key), None)
    if not terms and rank is None:
        return require(decision == "NoVector", error)
    score = hits[rank - 1]["score"] if rank else 0
    if not terms and score < 0.72:
        return require(decision == "Weak", error)
    if len(text.encode()) > 65536:
        return require(decision == "TooLong", error)
    if not text.strip():
        return require(decision == "MissingText", error)
    if codes and codes.isdisjoint(identifiers(text)):
        return require(decision == "MissingCode", error)
    # Status support needs words in both fields. The report does not say
    # which words triggered the native exception, even for an unpromoted hit.
    possible_status = any(map(str.isalpha, question)) and any(map(str.isalpha, text))
    if decision == "MissingValue" or (decision == "ConflictingStatus" and possible_status):
        return
    if terms:
        if decision == "Show":
            require(score > 0 and (rank == 1 or ("promoted" in row and score >= hits[0]["score"] * 0.5)), error)
        else:
            require(decision in ("Weak", "Ambiguous"), error)
        return
    # A clear cosine winner can still lack a local subject match.
    # Token matching stays native; exact codes take the other path.
    if decision == "Weak" and support and not codes:
        return
    gap = 0.015 if types and score >= 0.75 else 0.03
    separated = rank == 1 and len(hits) >= 2 and score - hits[1]["score"] >= gap
    supported = rank == 1 or ("promoted" in row and score >= hits[0]["score"] - 0.08)
    if decision == "Show":
        require(separated or (supported and (bool(codes) or possible_status)), error)
    else:
        require(decision == "Ambiguous" and not separated and not (codes and supported), error)


def answer_controls(orders, hits, decision):
    """Use cosine statistics to decide whether to show the evidence winner.

    >>> orders = dict(evidence=["b"], by_id=["a"], vector=["a"])
    >>> answer_controls(orders, [{"score": .86742982268012}], "Weak")
    {'always': True, 'agreement': False, 'score': False, 'gap': False, 'native': False}
    >>> hits = [{"score": .9}, {"score": .7}]
    >>> sample = ({"group": "example"}, {"b": 1}, orders, hits)
    >>> answer_metrics([sample], [{"answer": "Weak"}])["gap"]["correct"]
    1
    """
    first = orders["evidence"][:1]
    present = bool(first)
    # The hybrid branches use ID tie-breaking even for timestamp-sorted applications.
    return dict(always=present, agreement=present and first == orders["by_id"][:1] == orders["vector"][:1],
                score=present and bool(hits) and hits[0]["score"] > 0.86742982268012,
                gap=present and len(hits) >= 2 and hits[0]["score"] - hits[1]["score"] > 0.11822813605538607,
                native=decision == "Show")


def answer_metrics(samples, rows, vectors=True):
    """Report each rule overall and by group, retaining skipped rows as native abstentions.

    >>> sample = ({}, {}, dict(evidence=["a"], by_id=[], vector=["a"]), [{"score": .9}])
    >>> answer_metrics([sample], [{"evidence_skipped": "limit"}])["native"]["abstained"]
    1
    >>> lexical = ({}, {}, dict(evidence=["a"], by_id=["a"], vector=[]), [])
    >>> stats = answer_metrics([lexical], [{"answer": "Weak"}], vectors=False)
    >>> sorted(stats), sorted(stats["groups"]["ungrouped"])
    (['always', 'groups', 'native'], ['always', 'native'])
    """
    totals = collections.defaultdict(collections.Counter)
    groups = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for (query, truth, orders, hits), row in zip(samples, rows, strict=True):
        controls = answer_controls(orders, hits, row.get("answer"))
        group = query.get("group", "ungrouped")
        for rule, show in controls.items():
            if not vectors and rule not in ("always", "native"):
                continue
            outcome = "abstained"
            if show:
                if truth:
                    outcome = "correct" if truth.get(orders["evidence"][0]) else "wrong_target"
                else:
                    outcome = "false_positive"
            for counts in (totals[rule], groups[group][rule]):
                counts[outcome] += 1
                counts["positives"] += bool(truth)

    def measures(c):
        shown = c["correct"] + c["wrong_target"] + c["false_positive"]
        return dict(returned=shown, correct=c["correct"], wrong_target=c["wrong_target"],
                    false_positive=c["false_positive"], abstained=c["abstained"],
                    precision=c["correct"] / shown if shown else None,
                    correct_per_positive=c["correct"] / c["positives"] if c["positives"] else None)

    result = {rule: measures(c) for rule, c in totals.items()}
    result["groups"] = {g: {rule: measures(c) for rule, c in rules.items()} for g, rules in sorted(groups.items())}
    return result


def percentiles(values):
    ordered = sorted(values)
    require(all(type(x) is int and x >= 0 for x in ordered), "bad timing")
    return dict(samples=len(ordered), **{f"p{p}_us": ordered[math.ceil(p * len(ordered) / 100) - 1] / 1000
                                         for p in (50, 95) if ordered})


def support_plan(report, passages=False):
    """Require the combined question-and-evidence plan only for Support.

    >>> support_plan({}), support_plan(dict(support=True, questions=True, answer_type=False))
    (False, True)
    >>> support_plan(dict(support=True, questions=True, answer_type=True))
    Traceback (most recent call last):
    ...
    ValueError: bad support plan
    >>> support_plan(dict(support=True, questions=True), passages=True)
    Traceback (most recent call last):
    ...
    ValueError: bad support plan
    """
    support = report.get("support", False)
    require(type(support) is bool, "bad support marker")
    if support:
        require(report.get("questions") is True and report.get("answer_type", False) is False
                and (not passages or report.get("expanded") is True), "bad support plan")
    return support


def verify(data, report):
    docs = {d["id"]: d for d in data["documents"]}
    app = {d["id"]: d for d in data.get("batch", {}).get("documents", [])}
    require(report["documents"] == len(docs) == len(data["documents"]), "document count")
    require(len({q["id"] for q in data["queries"]}) == len(data["queries"]), "duplicate query")
    if report["dimensions"] and not report["fitted"]:
        require(report["model"] == f"{data['model']}/d{report['dimensions']}"
                and report["dimensions"] <= data["dimensions"], "model mismatch")
    rows = report["queries"]
    methods = report_modes(report)
    questions = report.get("questions", False)
    support = support_plan(report)
    if support:
        require(report.get("assess_answers") is True and "term_answers" in report, "missing support answer policy")
    require(type(questions) is bool and not (questions and app), "bad question plan")
    types = report.get("answer_type", False)
    lexical = report.get("lexical_fallback", False)
    require(type(types) is bool and type(lexical) is bool and not (questions and lexical)
            and (not types or lexical), "bad evidence plan")
    fallback = questions or lexical
    terms = bool(report.get("term_answers", False))
    if "term_answers" in report:
        require(report["term_answers"] is bool(report["fitted"] or (fallback and not report["dimensions"])),
                "bad local answer policy")
    answers = report.get("assess_answers", any("answer" in r for r in rows))
    if "assess_answers" in report:
        require(answers is bool(report["dimensions"] or fallback) and "evidence" in methods, "bad answer policy marker")
    if not answers:
        require(all("answer" not in r for r in rows), "unexpected answer decision")
    if answers:
        for r in rows:
            require(type(r["projected"]) is bool and
                    ("answer" in r) == ((r["projected"] or fallback) and "evidence_skipped" not in r),
                    f"query {r['id']}: inconsistent answer presence")
    samples = [check_row(r, q, docs, app, methods, fallback, terms, types, support)
               for r, q in zip(rows, data["queries"], strict=True)]
    for r in rows:
        if not report["fitted"]:
            require(r["projected"] == bool(report["dimensions"]), "wrong projection status")
        if not r["projected"]:
            require(not r["vector"] and all(r[m + "_ns"] == 0 for m in methods[1:-1]
                                           if not (fallback and m == "evidence")), "unexpected vector work")
    require(report["positives"] == sum(bool(s[1]) for s in samples), "positive count")
    modes = methods + ("routed",) if app else methods
    for mode in modes:
        check_scores(report[mode], quality(samples, mode), mode)
    result = {k: report[k] for k in ("model", "dimensions", "storage", "ef", "fitted", "index_bytes", "graph_bytes")}
    result["questions"] = questions
    result["support"] = support
    if "answer_type" in report:
        result.update(answer_type=types, lexical_fallback=lexical)
    result["term_answers"] = terms
    result["unprojectable"] = sum(not r["projected"] for r in rows) if report["dimensions"] else None
    result["timings"] = {k: percentiles(r[k + "_ns"] for r in rows if k == "lexical" or
                         (r["projected"] or (fallback and k == "evidence")) and
                         not (k == "evidence" and "evidence_skipped" in r)) for k in methods[:-1]}
    if "evidence" in methods:
        result["skipped"] = dict(collections.Counter(r["evidence_skipped"] for r in rows if "evidence_skipped" in r))
        result["promotions"] = dict(collections.Counter(r["promoted"] for r in rows if "promoted" in r))
    digest = hashlib.sha256()
    for row in rows:
        ranking = {k: v for k, v in row.items() if not k.endswith("_ns") and k != "answer"}
        digest.update(json.dumps(ranking, sort_keys=True, separators=(",", ":")).encode())
    result["ranking_sha256"] = digest.hexdigest()
    split = "dev" if all(s[0].get("split") == "dev" for s in samples) else "test"
    result["split"] = split
    test = [s for s in samples if s[0].get("split", "test") == split]
    if answers:
        selected = [r for s, r in zip(samples, rows) if s[0].get("split", "test") == split]
        result["answers"] = answer_metrics(test, selected, vectors=bool(report["dimensions"]))
    result["quality"] = {m: quality(test, m) for m in modes}
    result["negative_returns"] = {m: sum(not truth and bool(orders[m]) for _, truth, orders, _ in test)
                                  for m in modes}
    if any((s[0].get("lexical") or {}).get("tie_break") for s in test):
        result["quality"]["by_id"] = quality(test, "by_id")
        result["different_ties"] = sum(s[2]["lexical"] != s[2]["by_id"] for s in test)
    if len(test) < len(samples):
        require(all(s[0].get("split") in ("dev", "test") for s in samples), "unknown split")
        if report["dimensions"]:
            result["automatic"] = {mode: gate(samples, mode) for mode in ("always", "agreement", "score", "gap")}
    if any("group" in s[0] for s in test):
        groups = {}
        for group in sorted({s[0]["group"] for s in test if s[1] and "group" in s[0]}):
            subset = [s for s in test if s[1] and s[0].get("group") == group]
            groups[group] = dict(count=len(subset))
            for mode in modes:
                q = quality(subset, mode)
                second = sum(any(truth.get(key, 0) for key in orders[mode][:2]) for _, truth, orders, _ in subset)
                groups[group][mode] = [q["hit1"], second, q["hit5"]]
        result["groups"] = groups
    return result


def overlap(exact, approximate):
    """Compare graph hits with exhaustive search of the same stored coordinates."""
    counts = {}
    for k in (10, 100):
        hits = total = 0
        for expected, actual in zip(exact, approximate, strict=True):
            reference = set(expected[:k])
            total += len(reference)
            hits += len(reference.intersection(actual[:k]))
        counts[f"top{k}"] = dict(matches=hits, possible=total)
    return counts


def audit_cosine(data, report, counts):
    """Check exact rankings and reranked scores from the supplied binary32 values."""
    width = report["dimensions"]

    def decode(row, stored):
        raw = bytes.fromhex(row["vector"])
        require(len(raw) == 4 * data["dimensions"], "bad vector length")
        values = struct.unpack_from(f"<{width}f", raw)
        norm = math.hypot(*values)
        require(0 < norm < math.inf, "invalid vector prefix")
        if stored and report["storage"] == "I8":
            peak = max(map(abs, values))
            # Round ties away from zero. The query stays at full precision.
            values = tuple(math.copysign(math.floor(abs(x) / peak * 127 + 0.5), x) / 127 * peak for x in values)
            norm = math.hypot(*values)
        return values, norm

    docs = {d["id"]: decode(d, True) for d in data["documents"]}
    app = {d["id"]: d for d in data.get("batch", {}).get("documents", [])}
    for query, row in zip(data["queries"], report["queries"], strict=True):
        terms, norm = decode(query, False)

        def score(key):
            values, length = docs[key]
            return min(1.0, max(-1.0, math.sumprod(terms, values) / (norm * length)))

        hits = row["vector"]
        if report["ef"]:
            # Graphs can miss neighbors. Verify the scores of actual candidates.
            scores = {h["id"]: score(h["id"]) for h in hits}
            counts["graph_rows"] += 1
        else:
            scores = {d["id"]: score(d["id"]) for d in data["documents"] if eligible(query, d, app.get(d["id"]))}
            counts["exhaustive"] += len(scores)
            expected = heapq.nsmallest(100, scores, key=lambda k: (-scores[k], k))
            found = [h["id"] for h in hits]
            if expected == found:
                counts["identical"] += 1
            else:
                require(len(found) == len(expected) and all(abs(scores[x] - scores[y]) < 1e-12
                        for x, y in zip(expected, found)), f"query {query['id']}: wrong cosine ranking")
                counts["near_ties"] += 1
        for hit in hits:
            diff = abs(scores[hit["id"]] - hit["score"])
            require(diff < 1e-12, f"query {query['id']}: wrong cosine")
            counts["max_diff"] = max(counts["max_diff"], diff)
        counts["hit_scores"] += len(hits)


def summarize(path, reports, check_cosine=False):
    raw = path.read_bytes()
    data = json.loads(raw)
    summary = dict(documents=len(data["documents"]), queries=len(data["queries"]), runs=[],
                   input_sha256=hashlib.sha256(raw).hexdigest())
    del raw
    test = [q for q in data["queries"] if q.get("split", "test") == "test"]
    summary.update(test_positives=sum(bool(t["judgments"]) for t in test),
                   test_negatives=sum(not t["judgments"] for t in test))
    dev = [q for q in data["queries"] if q.get("split") == "dev"]
    summary.update(dev_positives=sum(bool(t["judgments"]) for t in dev),
                   dev_negatives=sum(not t["judgments"] for t in dev))
    if "startup_ns" in data:
        summary["encoder"] = dict(startup_ms=data["startup_ns"] / 1e6, documents_s=data["documents_ns"] / 1e9,
                                  **percentiles(t["encode_ns"] for t in data["queries"]))
        del data["startup_ns"], data["documents_ns"]
        for row in data["queries"]:
            del row["encode_ns"]

    def digest(obj):
        canonical = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    fixture = data.copy()
    if data.get("dimensions"):
        summary["vectors_sha256"] = digest(data)
        del fixture["model"], fixture["dimensions"]
        for key in ("documents", "queries"):
            fixture[key] = [{k: v for k, v in row.items() if k != "vector"} for row in data[key]]
    summary["fixture_sha256"] = digest(fixture)
    if check_cosine:
        summary["audit"] = dict(identical=0, near_ties=0, exhaustive=0, graph_rows=0, hit_scores=0, max_diff=0.0)
    baselines = {}
    exact, graphs = {}, []
    for report_path in reports:
        report = json.loads(report_path.read_bytes())
        require(report["input_sha256"] == summary["input_sha256"], f"{report_path}: mismatched input bytes")
        run = verify(data, report)
        lexical = [r["lexical"] for r in report["queries"]]
        plan = run["questions"], run["support"]
        require(baselines.setdefault(plan, lexical) == lexical, "lexical scores changed")
        if check_cosine and report["dimensions"] and not report["fitted"]:
            audit_cosine(data, report, summary["audit"])
        summary["runs"].append(run)
        key = report["model"], report["dimensions"], report["storage"]
        orders = [[h["id"] for h in q["vector"]] for q in report["queries"]]
        if report["ef"]:
            graphs.append((key, run, orders))
        else:
            require(exact.setdefault(key, orders) == orders, "non-repeatable exact vector ranking")
    for key, run, orders in graphs:
        if key in exact:
            run["overlap"] = overlap(exact[key], orders)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-cosine", action="store_true", help="recompute pretrained scores (Python 3.12+)")
    parser.add_argument("fixture", type=Path)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(summarize(args.fixture, args.reports, args.check_cosine), indent=2, allow_nan=False))
