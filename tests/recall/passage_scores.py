"""Optional independent check for lexical-only and exact F32 passage studies (Python 3.12+)."""

import collections
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile

from ir import require
from recall.report import identifiers


def decode(row, width):
    values = struct.unpack(f"<{width}f", bytes.fromhex(row["vector"]))
    norm = math.hypot(*values)
    require(0 < norm < math.inf, "invalid embedding")
    return values, norm


def neighbors(query, documents):
    values, norm = query
    best = {}
    for source, vectors in documents.items():
        pairs = [(min(1.0, max(-1.0, math.sumprod(values, v) / (norm * length))), i)
                 for i, (v, length) in enumerate(vectors)]
        best[source] = sorted(pairs, key=lambda p: (-p[0], p[1]))[:4]
    return dict(sorted(best.items(), key=lambda item: (-item[1][0][0], item[0]))[:12])


def relative_window(query, documents, window, counts):
    """Keep the independent order. Replay f64 rounding before dividing by a narrow range.

    >>> counts = collections.Counter()
    >>> q = ((1., 0.), 1.)
    >>> relative_window(q, {"s": [q]}, {"s": [(1., 0)]}, counts)
    {'s': [(1.0, 0)]}
    >>> relative_window(q, {"s": [q]}, {"s": [(0.99, 0)]}, counts)
    Traceback (most recent call last):
    ...
    ValueError: relative cosine
    """
    def scaled(pair):
        scale = max(map(abs, pair[0]))
        values = [v / scale for v in pair[0]]
        norm = 0.0
        for v in values:
            norm += v * v
        return values, norm

    x, nx = scaled(query)
    replay = {}
    for key, pairs in window.items():
        replay[key] = []
        for score, pos in pairs:
            y, ny = scaled(documents[key][pos])
            dot = 0.0
            for a, b in zip(x, y, strict=True):
                dot += a * b
            actual = min(1.0, max(-1.0, dot / math.sqrt(nx * ny)))
            diff = abs(score - actual)
            require(diff < 1e-12, "relative cosine")
            counts["max_cosine_error"] = max(counts["max_cosine_error"], diff)
            replay[key].append((actual, pos))
    return replay


def fuse(lexical, vector, constant, weight):
    """Keep the original top pair from the stronger branch. Vector wins equal votes."""
    totals, strongest, selected = collections.Counter(), {}, {}
    for kind, window, scale in (("lexical", lexical, 1), ("vector", vector, weight)):
        if not window:
            continue
        scores = [p[0][0] for p in window.values()]
        low, high = min(scores), max(scores)
        for rank, (key, pair) in enumerate(window.items(), 1):
            vote = pair[0][0]
            if constant == 0:
                vote = scale * ((vote - low) / (high - low) if high > low else 1)
            elif constant is not None:
                vote = scale / (constant + rank)
            totals[key] += vote
            if vote >= strongest.get(key, -math.inf):
                strongest[key], selected[key] = vote, (kind, pair)
    return totals, selected


def literal_choices(text, codes, whole, lexical, vector, selected):
    """Prefer a code in the winning pair to one in the other branch's best passage."""
    wanted = identifiers(text)
    if len(wanted) != 1:
        return {}
    choices = {}
    for key in set(list(lexical)[:8] + list(vector)[:8]):
        kind, pair = selected[key]
        alternate = vector if kind == "lexical" else lexical
        for candidates in (pair[:2], alternate.get(key, [])[:1]):
            found = {i for _, i in candidates if wanted <= codes[key, "whole" if whole else i]}
            if found:
                choices[key] = found
                break
    return choices


def check_page(hits, totals, selected, context, counts, choices=None, single_code=False, expanded=None):
    order = sorted(totals, key=lambda k: (-totals[k], k))
    front = next((k for k in order if choices and k in choices), None)
    moved = front is not None and front != order[0]
    expected = [front] + [k for k in order if k != front] if moved else order
    require([h["source"] for h in hits] == expected[:5], context + ": source order")
    for h in hits:
        key, pos = h["source"], h["ordinal"]
        kind, pair = selected[key]
        diff = abs(h["score"] - totals[key])
        require(diff < 1e-12, context + ": source score")
        counts["max_source_error"] = max(counts["max_source_error"], diff)
        allowed = choices.get(key) if choices else None
        require(not allowed or pos in allowed, context + ": required code match")
        forced = allowed and pair[0][1] not in allowed
        literal = bool(forced or (moved and key == front))
        require((h.get("promoted") == "Literal") == literal, context + ": literal precedence")
        if literal:
            counts["literal"] += 1
        elif h.get("promoted") == "AnswerType":
            counts["answer_type"] += 1
        elif h.get("promoted") == "Support":
            counts["support"] += 1
        elif "promoted" in h:
            counts["temporal"] += 1
        # A source promotion can mask a simultaneous change of citation.
        if not forced and (pos != pair[0][1] or ("promoted" in h and not literal)):
            rank = h.get("preference_rank", 2)
            # The first 0.14 study had no marker and used the original
            # 0.15 band at all four ranks. Preserve that replay separately.
            support = h.get("promoted") == "Support"
            band = 0.08 if support or (expanded and rank > 2) else 0.15
            floor = pair[0][0] * 0.5 if kind == "lexical" else pair[0][0] - band
            typed = h.get("promoted") == "AnswerType"
            if typed:
                require(rank == 2 and not single_code, context + ": answer type preference")
                floor = pair[0][0] * 0.8 if kind == "lexical" else pair[0][0] - 0.08
            require(choices is not None and "promoted" in h and order.index(key) < 8 and 2 <= rank <= len(pair)
                    and (rank == 2 or (not single_code and expanded is not False))
                    and pos == pair[rank - 1][1] and pair[rank - 1][0] >= floor - 1e-12,
                    context + ": preferred match")
            if not typed:
                counts[("support_rank_" if support else "temporal_rank_") + str(rank)] += 1
        other = pair[1:2] if pos == pair[0][1] else pair[:1]
        require(bool(other) == ("second" in h), context + ": runner-up presence")
        if other:
            score, ordinal = other[0]
            require(h["second"]["ordinal"] == ordinal and abs(h["second"]["score"] - score) < 1e-12,
                    context + ": runner-up")
            if choices is None:
                counts["second"] += 1
        counts["primary" if choices is None else "preferred"] += 1


def audit(data, report, th, codes):
    """Use a separate CLI only for lexical windows. Rebuild dense rankings and fusion here."""
    width = report["dimensions"]
    require(not report["ef"] and not report["fitted"] and
            (width == 0 or (0 < width <= 4096 and width == data["dimensions"] and report["storage"] == "F32")),
            "expected lexical-only or exact full-width pretrained F32")
    counts = collections.Counter()
    sources, docs = data["sources"], data["documents"]
    n = len(sources)

    def cli(*command, **request):
        return json.loads(subprocess.check_output([th, *command], input=json.dumps(request).encode()))

    if report.get("questions"):
        operation = "support-clauses" if report.get("support") else "question-clauses"
        clauses = [cli(operation, text=q["text"]) for q in data["queries"]]
    else:
        clauses = [[dict(field="body", kind="raw_term", text=t["text"])
                    for t in cli("analyze-tokens", text=q["text"])] for q in data["queries"]]
    with tempfile.TemporaryDirectory() as tmp:
        for layout in ("whole", "passage"):
            index = Path(tmp) / layout
            batch = dict(scope=data["scope"], sources=sources)
            whole = layout == "whole"
            if whole:
                batch["options"] = dict(max_bytes=65536)
                batch["sources"] = [dict(id=s["id"], messages=[dict(id="whole", text=docs[i]["body"])])
                                    for i, s in enumerate(sources)]
            cli("commit-passages", index, batch=batch)
            methods = {m["method"]: m["queries"] for m in report[layout]["methods"]}
            require(("evidence" if width else "lexical_evidence") in methods, "expected evidence methods")
            # Regroup ordinary scored hits independently, including ranks
            # three and four. Rebuild IDs using UTF-8 byte lengths.
            scope = data["scope"]
            ids, vectors = {}, collections.defaultdict(list)
            for doc in docs[:n] if whole else docs[n:]:
                parts = doc["id"].split(":")
                key = sources[int(parts[1])]["id"]
                pos = 0 if whole else int(parts[2])
                ids[f"p1:{len(scope.encode())}:{scope}:{len(key.encode())}:{key}:{100000+pos}"] = key, pos
                if width:
                    vectors[key].append(decode(doc, width))
            for i, q in enumerate(data["queries"]):
                page = cli("search", index, clauses=clauses[i], limit=len(ids),
                           tags=[dict(name="scope", value=scope)])
                grouped = collections.defaultdict(list)
                require(len(page["hits"]) == page["total"], "truncated lexical reference")
                for hit in page["hits"]:
                    key, pos = ids[hit["id"]]
                    grouped[key].append((hit["score"], pos))
                order = sorted(grouped, key=lambda key: (-grouped[key][0][0], key))
                lexical = {key: sorted(grouped[key], key=lambda v: (-v[0], v[1]))[:4] for key in order[:12]}
                vector = neighbors(decode(q, width), vectors) if width else {}
                if width:
                    counts["cosines"] += report[layout]["documents"]
                for name, constant, weight in (("lexical", None, 0), ("vector", None, 1), ("hybrid", 60, 1),
                                               ("weighted", 1, 2), ("relative", 0, 4), ("rrf6", 1, 6)):
                    if not width and name != "lexical":
                        break
                    words = {} if name == "vector" else lexical
                    dense = vector if weight else {}
                    scores, pairs = fuse(words, dense, constant, weight)
                    if name == "relative":
                        rounded = relative_window(decode(q, width), vectors, dense, counts)
                        replay, replay_pairs = fuse(words, rounded, constant, weight)
                        # The accurate reference still decides the order and which
                        # branch supplied each passage. Check both orders and the
                        # actual score against a separate, operation-order replay.
                        order = sorted(scores, key=lambda k: (-scores[k], k))
                        require(order[:5] == sorted(replay, key=lambda k: (-replay[k], k))[:5],
                                "relative source order")
                        for k in order[:5]:
                            require(pairs[k][0] == replay_pairs[k][0], "relative citation branch")
                            counts["max_relative_error"] = max(counts["max_relative_error"], abs(scores[k] - replay[k]))
                        scores = replay
                    where = f"{layout} {name} query {i}"
                    check_page(methods[name][i]["hits"], scores, pairs, where, counts)
                    if name in ("lexical", "rrf6"):
                        choices = literal_choices(q["text"], codes, whole, words, dense, pairs)
                        method = "lexical_evidence" if name == "lexical" else "evidence"
                        check_page(methods[method][i]["hits"], scores, pairs, where + " preference", counts,
                                   choices, len(identifiers(q["text"])) == 1, report.get("expanded"))
                        counts["pairs"] += 1
    return dict(counts)
