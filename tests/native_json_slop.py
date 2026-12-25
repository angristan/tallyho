"""Pipe the native json-slop probe's stdout into python3 -ISB tests/native_json_slop.py ./th."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


def flatten(value, keys=()):
    # The fixture contains only ASCII words separated by spaces.
    if isinstance(value, dict):
        for key, child in value.items():
            yield from flatten(child, keys + (key,))
    elif isinstance(value, list):
        for child in value:
            yield from flatten(child, keys)
    else:
        for word in value.split():
            yield keys, word


def check_reference(cases):
    # These witnesses distinguish actual positive slop from parser slop zero.
    probes = {(tuple(c["keys"]), c["text"], tuple(c["positions"]), c["slop"]): c["hits"]
              for c in cases}
    if len(probes) != 45 or len(cases) != len(probes):
        raise ValueError("incomplete or duplicate reference cases")
    for keys, phrase, positions, key, threshold in [
        (("a",), "red fox", (0, 1), "exact", 0),
        (("a",), "red fox", (0, 1), "gap", 1),
        (("a",), "red fox", (0, 1), "reverse", 2),
        (("a",), "red fox", (0, 1), "split", 1),
        (("a",), "red fox", (0, 1), "roots", 1),
        (("a",), "red fox", (0, 1), "empty_between", 2),
        (("a",), "red fox", (0, 1), "separate", None),
        (("a",), "red red", (0, 1), "single", 1),
        (("a",), "red fox", (0, 2), "split", 0),
        (("b",), "red fox", (0, 1), "other", 0),
        (("items", "a"), "red fox", (0, 1), "nested", 1),
    ]:
        for slop in (0, 1, 2, 3, 5):
            hits = probes[keys, phrase, positions, slop]
            if (key in hits) != (threshold is not None and slop >= threshold):
                raise ValueError(("unexpected native witness", keys, phrase, positions, key, slop))


def compare(th, root, rows, cases):
    def cli(op, request):
        result = subprocess.run([th, op, root], input=json.dumps(request), text=True,
                                capture_output=True, timeout=30)
        if result.returncode:
            raise ValueError((op, request, result.stderr))
        return json.loads(result.stdout)

    schema = dict(fields=[dict(name="meta", kind="Json", multiple=True)])
    docs = [dict(id=key, fields=[dict(name="meta", value=dict(Json=dict(value=json.dumps(obj))))
                                for obj in roots]) for key, roots in rows.items()]
    cli("commit-typed", dict(schema=schema, documents=docs))
    tokens = [list(flatten(roots)) for roots in rows.values()]
    avgdl = sum(map(len, tokens)) / len(rows)
    checked = 0
    errors = []
    for case in cases:
        keys, text = case["keys"], case["text"]
        expected = case["hits"]
        label = (keys, text, case["positions"], case["slop"])
        idf = 0.0
        for word in text.split():
            df = sum((tuple(keys), word) in row for row in tokens)
            idf += math.log((len(rows) + 1) / (df + 0.5))
        for kind in ("Text", "ScoredPhrase"):
            clause = dict(field="meta", kind="json", slop=case["slop"], positions=case["positions"],
                          tantivy_slop=True, tantivy_json_positions=True,
                          json={kind: dict(keys=keys, text=text)})
            page = cli("search", dict(clauses=[clause], tantivy_stats=True, limit=len(rows)))
            actual = {h["id"]: h["score"] for h in page["hits"]}
            if page["total"] != len(expected) or actual.keys() != expected.keys():
                errors.append((label, kind, "missing", sorted(expected.keys() - actual.keys()),
                               "extra", sorted(actual.keys() - expected.keys()), "total", page["total"]))
            for key in sorted(expected.keys() & actual.keys()):
                score = actual[key]
                if kind == "Text":
                    if score != 1.0:
                        errors.append((label, kind, key, score))
                    continue
                # JSON has unit fieldnorm. Invert BM25 to compare the frequency
                # with the native explanation independently of float rounding.
                tf = score * (0.3 + 0.9 / avgdl) / (2.2 * idf - score)
                want = expected[key]
                if not (math.isclose(score, want["score"], rel_tol=2e-5, abs_tol=1e-6)
                        and math.isclose(tf, want["tf"], abs_tol=1e-6)):
                    errors.append((label, key, "native", want, "th", dict(score=score, tf=tf)))
                checked += 1
    if errors:
        raise ValueError(f"{len(errors)} mismatches, first ten: {errors[:10]}")
    print(f"{len(rows)} rows, {len(cases)} native JSON phrases × 2 predicates, "
          f"{checked} scores and frequencies matched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("th")
    args = parser.parse_args()
    reference = json.load(sys.stdin)
    if not reference["version"].startswith("tantivy v0.26.2,"):
        raise ValueError(reference["version"])
    check_reference(reference["cases"])
    with tempfile.TemporaryDirectory() as root:
        compare(args.th, root, reference["rows"], reference["cases"])
