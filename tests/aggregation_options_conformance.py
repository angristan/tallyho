"""Optional differential test. See docs/testing/aggregation-conformance.md#check-paginated-hits-and-sibling-metrics-together."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


KINDS = dict(team="Keyword", group="I64", rank="I64", n="I64", tag="Keyword")
FIELDS = ["tag", "n", "rank", "group"]
SPECS = [
    dict(name="teams", level=dict(kind="terms", field="team")),
    dict(name="page", parent=0, level=dict(kind="top_hits", size=2), hit_offset=1,
         hit_sort=[dict(field="group", ascending=True), dict(field="rank", ascending=False)],
         docvalue_fields=FIELDS, docvalue_occurrences=True),
    dict(name="stats", parent=0, level=dict(kind="extended_stats", field="n", missing="-10")),
    dict(name="values", parent=0, level=dict(kind="value_count", field="n", missing="-10")),
]


def doc(key, teams, group, rank, numbers):
    return dict(id=key, team=teams.split(), group=[group], rank=[rank], n=numbers, tag=[key, "x", key])


BATCHES = [
    ([doc("a", "red blue", 1, 2, [3, 3]), doc("b", "red", 1, 5, []),
      doc("c", "blue", 2, 4, [-2]), doc("d", "blue", 2, 8, [0, 7]),
      doc("e", "red blue", 1, 3, [])], []),
    ([doc("d", "red", 1, 1, []), doc("f", "blue", 2, 9, [6, 6])], ["b"]),
]


def typed(docs, deletes):
    fields = [dict(name=f, kind=k, multiple=f in ("team", "tag", "n")) for f, k in KINDS.items()]
    documents = [dict(id=d["id"], fields=[dict(name=f, value={k: dict(value=v)})
                                          for f, k in KINDS.items() for v in d[f]]) for d in docs]
    return dict(schema=dict(fields=fields), documents=documents, deletes=deletes)


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(f"unexpected binding: {tv.__version__}")
    builder = tv.SchemaBuilder()
    for field in ("id", "tag", "team"):
        builder.add_text_field(field, fast=True, tokenizer_name="raw", index_option="basic")
    for field in ("group", "rank", "n"):
        builder.add_integer_field(field, fast=True, indexed=True)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for docs, deletes in BATCHES:
        for key in deletes:
            writer.delete_documents_by_term("id", key)
        for row in docs:
            writer.delete_documents_by_term("id", row["id"])
            item = tv.Document(id=row["id"])
            for field, kind in KINDS.items():
                add = item.add_integer if kind == "I64" else item.add_text
                for value in row[field]:
                    add(field, value)
            writer.add_document(item)
        writer.commit()
        index.reload()
        yield snapshot(tv, index.searcher())
    writer.wait_merging_threads()


def projected(hit):
    return [dict(name=f, values=[{KINDS[f]: dict(value=v)} for v in hit[f]]) for f in FIELDS]


def snapshot(tv, searcher):
    page = {"size": 2, "from": 1, "sort": [{"group": "asc"}, {"rank": "desc"}],
            "docvalue_fields": ["id", *FIELDS]}
    metric = dict(field="n", missing=-10)
    children = dict(page=dict(top_hits=page), stats=dict(extended_stats=metric),
                    values=dict(value_count=metric))
    request = dict(teams=dict(terms=dict(field="team"), aggs=children))
    rows = []
    for bucket in searcher.aggregate(tv.Query.all_query(), request)["teams"]["buckets"]:
        path = ["teams", bucket["key"]]
        count = bucket["doc_count"]
        hits = [h["docvalue_fields"] for h in bucket["page"]["hits"]]
        rows.append((path, dict(count=count)))
        rows.append((path + ["page", "hits"], dict(count=count, hits=[h["id"][0] for h in hits],
                                                   hit_fields=[projected(h) for h in hits])))
        rows.append((path + ["stats", "n"], bucket["stats"]))
        rows.append((path + ["values", "n"], dict(count=bucket["values"]["value"])))
    return rows


def compare(actual, expected):
    by_path = {tuple(row["path"]): row for row in actual}
    if len(actual) != len(by_path) or set(by_path) != {tuple(path) for path, _ in expected}:
        raise ValueError(f"unexpected or duplicate paths: {[r['path'] for r in actual]}")
    for path, fields in expected:
        row = by_path[tuple(path)]
        for field, want in fields.items():
            got = row[field]
            if field == "hits":
                got = [hit["id"] for hit in got]
            if field == "std_deviation_bounds":
                equal = got.keys() == want.keys() and all(close(got[k], v) for k, v in want.items())
            elif field in ("count", "sum", "min", "max", "hits", "hit_fields"):
                equal = got == want
            else:
                equal = close(got, want)
            if not equal:
                raise ValueError(f"{path}/{field}: got {got}, expected {want}")


def close(x, y):
    return math.isclose(x, y, rel_tol=1e-12, abs_tol=1e-12)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    args = parser.parse_args()
    worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
    report = json.loads(subprocess.check_output(worker))
    rows = []
    with tempfile.TemporaryDirectory() as root:
        def cli(op, data):
            p = subprocess.run([args.th, op, root], input=json.dumps(data), text=True, capture_output=True)
            if p.returncode:
                raise ValueError(f"{op} exited {p.returncode}: {p.stderr.strip()}")
            return json.loads(p.stdout)

        for gen, ((docs, deletes), snapshot) in enumerate(zip(BATCHES, report.pop("snapshots"), strict=True), 1):
            if cli("commit-typed", typed(docs, deletes))["generation"] != gen:
                raise ValueError("unexpected generation")
            row = dict(generation=gen, case="terms/page+stats+values")
            rows.append(row)
            try:
                compare(cli("aggregate-tree", dict(tree=dict(specs=SPECS))), snapshot)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                row["error"] = str(exc)
                print(f"{gen}: {exc}", file=sys.stderr)
    failures = sum("error" in row for row in rows)
    print(json.dumps(dict(**report, checks=len(rows), failures=failures, rows=rows),
                     allow_nan=False))
    return int(bool(failures))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(dict(version=tantivy.__version__, snapshots=list(reference(tantivy))), allow_nan=False))
    else:
        sys.exit(main())
