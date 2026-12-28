"""Optional synthetic comparison with tantivy-py 0.26.2. See docs/search/scoring.md#weight-scores-by-a-numeric-field."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


# All three fast fields use the same insertion order, including repeated values.
FIELDS = {
    "signed": ("I64", "integer", [-(2**63), 0, 6, 14, 2**63 - 1]),
    "unsigned": ("U64", "unsigned", [0, 1, 6, 2**63, 2**64 - 1]),
    "floating": ("F64", "float", [-2.5, 0.0, 0.25, 6.5, 1e30]),
}
ROWS = {
    "a": [], "b": [0, 4], "c": [1], "d": [2, 0, 4],
    "e": [3, 1], "f": [4], "g": [2, 2], "h": [0],
}


def text(key):
    return "blue" if key == "h" else ("red red fox" if key in "bc" else "red fox")


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("key", stored=True, tokenizer_name="raw")
    builder.add_text_field("body")
    builder.add_boolean_field("flag", fast=True)
    builder.add_integer_field("slow", indexed=True, fast=False)
    for field, (_, method, _) in FIELDS.items():
        getattr(builder, f"add_{method}_field")(field, fast=True, indexed=False, stored=False)
    index = tv.Index(builder.build())
    writer = index.writer(num_threads=1)
    for key, positions in ROWS.items():
        doc = tv.Document(key=key, body=text(key))
        for field, (_, method, values) in FIELDS.items():
            for i in positions:
                getattr(doc, "add_" + method)(field, values[i])
        writer.add_document(doc)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()
    for field in ("unknown", "", "flag", "slow"):
        try:
            searcher.search(tv.Query.all_query(), weight_by_field=field)
        except ValueError:
            continue
        raise ValueError(f"Tantivy accepted {field!r}")
    results = []
    for kind, query in (("all", tv.Query.all_query()),
                        ("term", tv.Query.term_query(index.schema, "body", "red"))):
        for field in (None, *FIELDS):
            page = searcher.search(query, limit=100, weight_by_field=field)
            scores = {searcher.doc(addr).get_first("key"): score for score, addr in page.hits}
            if len(scores) != page.count:
                raise ValueError(page)
            if kind == "all" and field:
                values = FIELDS[field][2]
                for key, positions in ROWS.items():
                    value = values[positions[0]] if positions else 0
                    expected = math.log2(2 + max(0, value))
                    if not math.isclose(scores[key], expected, rel_tol=1e-6):
                        raise ValueError((field, key, scores[key], expected))
            results.append((kind, field, scores))
    return results


def compare(th, root, results):
    def cli(op, request, *args):
        p = subprocess.run([th, op, root, *args], input=json.dumps(request), text=True,
                           capture_output=True, timeout=20)
        if p.returncode:
            raise ValueError((op, request, p.stderr))
        return json.loads(p.stdout)

    schema = dict(fields=[dict(name="body", kind="Text")] + [
        dict(name=name, kind=kind, multiple=True, fast=True, indexed=False, stored=False)
        for name, (kind, _, _) in FIELDS.items()
    ])
    docs = []
    for key, positions in ROWS.items():
        fields = [dict(name="body", value=dict(Text=dict(value=text(key))))]
        fields.extend(dict(name=name, value={kind: dict(value=values[i])})
                      for name, (kind, _, values) in FIELDS.items() for i in positions)
        docs.append(dict(id=key, fields=fields))
    cli("commit-typed", dict(schema=schema, documents=docs, deletes=[]))
    for kind, field, expected in results:
        clause = dict(kind="all") if kind == "all" else dict(field="body", text="red")
        q = dict(clauses=[clause], tantivy_norms=True, tantivy_stats=True)
        if field:
            q["weight_by_field"] = field
        page = cli("search", q)
        hits = page["hits"]
        if page["total"] != len(expected) or len(hits) != len(expected):
            raise ValueError((q, page))
        if {h["id"] for h in hits} != expected.keys():
            raise ValueError((q, page, expected))
        for hit, ranked in zip(hits, sorted(expected.values(), reverse=True), strict=True):
            for score in (expected[hit["id"]], ranked):
                if not math.isclose(hit["score"], score, rel_tol=3e-6):
                    raise ValueError((q, hit, score))
        why = cli("explain", q, "d")
        if ("weight_factor" in why) != bool(field) or why["score"] != next(
                h["score"] for h in hits if h["id"] == "d"):
            raise ValueError((q, why))
        if cli("search", dict(q, offset=1, limit=2))["hits"] != hits[1:3]:
            raise ValueError(("pagination", q))
        if cli("search-sorted", dict(query=q, keys=[dict(field="", kind="score")])) != page:
            raise ValueError(("score sort", q))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(reference(tantivy), allow_nan=False))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("th", nargs="?", help="optional path to the Tallyho CLI")
        parser.add_argument("--binding", required=True, help="trusted site-packages directory")
        args = parser.parse_args()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
        results = json.loads(subprocess.check_output(worker))
        print(f"Tantivy 0.26.2: {len(results)} pages and four field validation probes passed")
        if args.th:
            with tempfile.TemporaryDirectory() as root:
                compare(args.th, root, results)
            print(f"Tallyho: {sum(len(scores) for _, _, scores in results)} scores matched")
