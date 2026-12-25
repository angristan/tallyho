"""Optional synthetic fast JSON comparison: [th] --binding TRUSTED_SITE_PACKAGES."""

import argparse
import json
import subprocess
import sys
import tempfile


# None omits j entirely. The numeric path contains -3, 2, 2, 4, 5, 2.
ROWS = {
    "zero": {"a": 0}, "false": {"a": False}, "empty": {"a": ""},
    "null": {"a": None}, "object": {"a": {}}, "array": {"a": []},
    "void": {"a": [None, {}, [], {"b": None}]}, "blank": {}, "missing": None,
    "prefix": {"aa": 1}, "nested": {"a": {"b": {"c": True}}},
    "literal": {"a.b": 99}, "child": {"a.b": {"c": False}},
    "repeat": {"a": [{"b": [-3, 2, 2]}, {"b": 4}]},
    "mixed": {"a": [[False], None, {"b": [[5], 2]}]},
}
# Decoded keys, exact IDs, additional IDs when including descendants.
CASES = [
    ([], "", "zero false empty prefix nested literal child repeat mixed"),
    (["a"], "zero false empty mixed", "nested repeat"),
    (["a", "b"], "repeat mixed", "nested"),
    (["a", "b", "c"], "nested", ""),
    (["a.b"], "literal", "child"),
    (["a.b", "c"], "child", ""),
    (["a", "missing"], "", ""),
]


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    # The public builder also indexes j. Exists and aggregations use its fast columns.
    builder.add_json_field("j", fast=True, tokenizer_name="raw", expand_dots_enabled=False)
    index = tv.Index(builder.build())
    writer = index.writer(num_threads=1)
    for key, obj in ROWS.items():
        doc = tv.Document(id=key)
        if obj is not None:
            doc.add_json("j", json.dumps(obj))
        writer.add_document(doc)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    se = index.searcher()
    cases = []
    for keys, exact, descendants in CASES:
        path = ".".join(["j"] + [key.replace(".", r"\.") for key in keys])
        for subpaths in (False, True):
            query = tv.Query.exists_query(path, json_subpaths=subpaths)
            result = se.search(query, limit=100)
            ids = exact.split() + (descendants.split() if subpaths else [])
            hits = sorted([se.doc(addr).get_first("id"), score] for score, addr in result.hits)
            check((path, subpaths), hits, sorted([key, 1.0] for key in ids))
            cases.append([keys, subpaths, hits])

    agg = se.aggregate(tv.Query.all_query(), {
        "tags": {"terms": {"field": "j.a.b"}}, "totals": {"stats": {"field": "j.a.b"}},
    })
    terms = {str(b["key"]): b["doc_count"] for b in agg["tags"]["buckets"]}
    check("terms", terms, {"-3": 1, "2": 2, "4": 1, "5": 1})
    check("stats", agg["totals"], dict(count=6, sum=12, min=-3, max=5, avg=2))
    return cases, terms, agg["totals"]


def compare(th, root, cases, terms, stats):
    def cli(op, data):
        proc = subprocess.run([th, op, root], input=json.dumps(data), text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{op}: {proc.stderr}")
        return json.loads(proc.stdout)

    schema = dict(fields=[dict(name="j", kind="Json", indexed=False, fast=True, stored=False)])
    documents = [dict(id=k, source=json.dumps({} if obj is None else {"j": obj}))
                 for k, obj in ROWS.items()]
    check("import-json", cli("import-json", dict(schema=schema, documents=documents)), dict(generation=1))
    for keys, subpaths, expected in cases:
        query = dict(FastExists=dict(keys=keys, subpaths=subpaths))
        clause = dict(kind="json", field="j", json=query)
        page = cli("search", dict(clauses=[clause], limit=100))
        check(query, page["total"], len(expected))
        check(query, sorted([h["id"], h["score"]] for h in page["hits"]), expected)

    path = dict(field="j", keys=["a", "b"], kind="I64")
    specs = [dict(name=name, level=dict(kind=kind, json=path))
             for name, kind in (("tags", "terms"), ("totals", "stats"))]
    rows = cli("aggregate-tree", dict(tree=dict(specs=specs)))
    want = {("tags", key): dict(count=count) for key, count in terms.items()}
    want["totals", "j"] = stats
    check("paths", sorted(tuple(row["path"]) for row in rows), sorted(want))
    for row in rows:
        expected = want[tuple(row["path"])]
        check(row["path"], {k: row[k] for k in expected}, expected)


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
        print(f"Tantivy 0.26.2: {len(results[0])} JSON existence checks plus terms and stats passed")
        if args.th:
            with tempfile.TemporaryDirectory() as root:
                compare(args.th, root, *results)
            print("Tallyho fast-only JSON matched Tantivy")
