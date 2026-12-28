"""Optional aggregation differential test. See docs/testing/aggregation-conformance.md."""

import argparse
import json
import subprocess
import sys
import tempfile


KINDS = dict(rank="I64", n="I64", tag="Keyword", color="Keyword")


def doc(key, rank, values, tags, colors):
    return dict(id=key, rank=[rank], n=values, tag=tags.split(), color=colors.split())


def typed(batch):
    schema = dict(fields=[dict(name=f, kind=k, multiple=f != "rank") for f, k in KINDS.items()])
    docs = [dict(id=d["id"], fields=[dict(name=f, value={k: dict(value=v)})
                                    for f, k in KINDS.items() for v in d[f]])
            for d in batch["documents"]]
    return dict(schema=schema, documents=docs, deletes=batch["deletes"])


def batches():
    yield dict(documents=[
        doc("a", 1, [-3, 2, 20], "red blue red", "x y"),
        doc("b", 2, [0, 20], "red", "x"),
        doc("c", 4, [-3, 7], "green blue", "y"),
        doc("d", 8, [], "blue", "x"),
        doc("e", 16, [10], "", "y"),
        doc("f", 32, [2, 25], "green", ""),
    ], deletes=[])
    yield dict(documents=[doc("a", 64, [-5, 6], "green red", "z")], deletes=["c"])
    yield dict(documents=[doc("a", 1, [0, 25], "blue", "x y")], deletes=["b"])


def generations():
    for batch in batches():
        yield batch, cases
    yield dict(documents=[doc("a", 1, [1, 2, 12], "a", ""),
                          doc("b", 2, [2, 2], "b", "")], deletes=["d", "e", "f"]), value_cases


def spec(name, kind, field="", parent=None, **options):
    row = dict(name=name, level=dict(kind=kind, field=field, **options))
    if parent is not None:
        row["parent"] = parent
    return row


def cases(tv, index):
    q, s = tv.Query, index.searcher()

    def buckets(**agg):
        return s.aggregate(q.all_query(), {"root": agg})["root"]["buckets"]

    for field, missing in (("tag", "none"), ("n", 99)):
        opts = dict(numeric_type="i64") if field == "n" else {}
        specs = [spec("keys", "terms", field, missing=str(missing), **opts),
                 spec("stats", "stats", "n", 0)]
        rows = []
        children = {"stats": {"stats": {"field": "n"}}}
        for b in buckets(terms=dict(field=field, missing=missing), aggs=children):
            path = ["keys", str(b["key"])]
            rows.append((path, dict(count=b["doc_count"])))
            stats = b["stats"]
            if stats["count"]:
                fields = ("count", "min", "max", "sum", "avg")
                rows.append((path + ["stats", "n"], {k: stats[k] for k in fields}))
        yield field, specs, rows

    for direction in ("asc", "desc"):
        specs = [dict(spec("tags", "terms", "tag", size=2), order_by="total", order_direction=direction),
                 spec("total", "sum", "rank", 0), spec("best", "top_hits", "rank", 0, size=2)]
        children = {"total": {"sum": {"field": "rank"}},
                    "best": {"top_hits": dict(size=2, sort=[{"rank": "desc"}], docvalue_fields=["id"])}}
        rows = []
        for b in buckets(terms=dict(field="tag", size=2, order={"total": direction}), aggs=children):
            path = ["tags", b["key"]]
            ids = [hit["docvalue_fields"]["id"][0] for hit in b["best"]["hits"]]
            rows.extend([(path, dict(count=b["doc_count"])),
                         (path + ["total", "rank"], dict(sum=b["total"]["value"])),
                         (path + ["best", "hits"], dict(count=b["doc_count"], hits=ids))])
        yield "order/" + direction, specs, rows

    hist = dict(field="n", interval=5, min_doc_count=0)
    yield "histogram", [spec("bins", "histogram", **hist)], [
        (["bins", str(int(b["key"]))], dict(count=b["doc_count"])) for b in buckets(histogram=hist)]

    bounds = [{"to": 0}, {"from": 0, "to": 10}, {"from": 10}]
    ranges = [dict(key=str(i), **{k + "_value": v for k, v in span.items()})
              for i, span in enumerate(bounds)]
    specs = [spec("groups", "terms", "tag"),
             spec("bands", "range", "n", 0, ranges=ranges, min_doc_count=0)]
    rows = []
    for b in buckets(terms=dict(field="tag"), aggs=dict(bands=dict(range=dict(field="n", ranges=bounds)))):
        path = ["groups", b["key"]]
        rows.append((path, dict(count=b["doc_count"])))
        for band in b["bands"]["buckets"]:
            span = {k: band[k] for k in ("from", "to") if k in band}
            rows.append((path + ["bands", str(bounds.index(span))], dict(count=band["doc_count"])))
    yield "range", specs, rows

    rows = []
    for b in buckets(terms=dict(field="tag"), aggs=dict(colors=dict(terms=dict(field="color")))):
        for color in b["colors"]["buckets"]:
            key = json.dumps([b["key"], color["key"]], separators=(",", ":"))
            rows.append((["pairs", key], dict(count=color["doc_count"])))
    yield "pairs", [dict(spec("pairs", "multi_terms"), fields=["tag", "color"])], rows

    filters = [dict(name=t, query=dict(clauses=[dict(kind="tag", field="tag", text=t)]))
               for t in ("red", "blue")]
    specs = [dict(spec("single", "filter"), filter=filters[0]["query"]),
             dict(spec("many", "filters"), filters=filters), spec("absent", "missing", "n")]
    rows = []
    for f in filters:
        term = q.term_query(index.schema, "tag", f["name"], "basic")
        rows.append((["many", f["name"]], dict(count=s.search(term).count)))
    rows.append((["single", "match"], rows[0][1]))
    rows.append((["absent", "n"], dict(count=s.num_docs - s.search(q.exists_query("n")).count)))
    yield "filters", specs, rows


def value_cases(tv, index):
    searcher = index.searcher()
    children = dict(stats=dict(stats=dict(field="n")), total=dict(sum=dict(field="rank")),
                    ids=dict(terms=dict(field="tag")),
                    best=dict(top_hits=dict(size=4, sort=[{"rank": "desc"}], docvalue_fields=["id"])))
    for kind, options, reference_options in (
        ("range", dict(ranges=[dict(key="low", to_value=5), dict(key="high", from_value=5)]),
         dict(ranges=[{"to": 5}, {"from": 5}])),
        ("histogram", dict(interval=5), dict(interval=5, min_doc_count=1)),
    ):
        specs = [spec("values", kind, "n", count_values=True, min_doc_count=1, **options),
                 spec("stats", "stats", "n", 0), spec("total", "sum", "rank", 0),
                 spec("ids", "terms", "tag", 0), spec("best", "top_hits", "rank", 0, size=4)]
        agg = {kind: dict(field="n", **reference_options), "aggs": children}
        rows = []
        for b in searcher.aggregate(tv.Query.all_query(), {"root": agg})["root"]["buckets"]:
            key = str(int(b["key"])) if kind == "histogram" else ("low" if b.get("to") == 5 else "high")
            path = ["values", key]
            ids = [hit["docvalue_fields"]["id"][0] for hit in b["best"]["hits"]]
            rows.extend([(path, dict(count=b["doc_count"])),
                         (path + ["stats", "n"], {k: b["stats"][k] for k in ("count", "min", "max", "sum", "avg")}),
                         (path + ["total", "rank"], dict(sum=b["total"]["value"])),
                         (path + ["best", "hits"], dict(count=b["doc_count"], hits=ids))])
            for term in b["ids"]["buckets"]:
                rows.append((path + ["ids", term["key"]], dict(count=term["doc_count"])))
        yield "values/" + kind, specs, rows


def projection_case(tv, index):
    def projected(name, values):
        kind = KINDS[name]
        if kind == "Keyword":  # Tallyho fast keywords keep the first occurrence.
            values = dict.fromkeys(values)
        return dict(name=name, values=[{kind: dict(value=v)} for v in values])

    fields = ["tag", "rank", "n", "color"]
    best = dict(spec("best", "top_hits", "rank", size=6, order="desc"), docvalue_fields=fields)
    options = dict(size=6, sort=[{"rank": "desc"}], docvalue_fields=["id", *fields])
    result = index.searcher().aggregate(tv.Query.all_query(), {"best": dict(top_hits=options)})
    hits = [hit["docvalue_fields"] for hit in result["best"]["hits"]]
    projections = [[projected(f, hit[f]) for f in fields] for hit in hits]
    expected = dict(hits=[hit["id"][0] for hit in hits], hit_fields=projections)
    return "projection", [best], [(["best", "hits"], expected)]


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(f"unexpected binding: {tv.__version__}")
    builder = tv.SchemaBuilder()
    for field in ("id", "tag", "color"):
        builder.add_text_field(field, fast=True, tokenizer_name="raw", index_option="basic")
    for field in ("n", "rank"):
        builder.add_integer_field(field, fast=True, indexed=True)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for batch, checks in generations():
        for key in batch["deletes"]:
            writer.delete_documents_by_term("id", key)
        for row in batch["documents"]:
            writer.delete_documents_by_term("id", row["id"])
            item = tv.Document(id=row["id"])
            for field, kind in KINDS.items():
                add = item.add_integer if kind == "I64" else item.add_text
                for value in row[field]:
                    add(field, value)
            writer.add_document(item)
        writer.commit()
        index.reload()
        yield [*checks(tv, index), projection_case(tv, index)]
    writer.wait_merging_threads()


def compare(name, actual, expected):
    paths = [tuple(row["path"]) for row in actual]
    want = [tuple(path) for path, _ in expected]
    if sorted(paths) != sorted(want) or len(set(paths)) != len(paths):
        raise ValueError(f"paths {paths} expected {want}")
    if (name.startswith("order/") or name == "histogram") and paths != want:
        raise ValueError(f"order {paths} expected {want}")
    if name == "values/histogram" and [p for p in paths if len(p) == 2] != [p for p in want if len(p) == 2]:
        raise ValueError(f"bin order {paths} expected {want}")
    by_path = dict(zip(paths, actual))
    for path, fields in expected:
        row = by_path[tuple(path)]
        for field, value in fields.items():
            got = row[field]
            if field == "hits":
                got = [hit["id"] for hit in got]
            if got != value:
                raise ValueError(f"{path}/{field}: {got} expected {value}")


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

        snapshots = zip(generations(), report.pop("snapshots"), strict=True)
        for gen, ((batch, _), snapshot) in enumerate(snapshots, 1):
            if cli("commit-typed", typed(batch))["generation"] != gen:
                raise ValueError("unexpected generation")
            for name, specs, expected in snapshot:
                row = dict(generation=gen, case=name)
                rows.append(row)
                try:
                    compare(name, cli("aggregate-tree", dict(tree=dict(specs=specs))), expected)
                except (ValueError, KeyError) as exc:
                    row["error"] = str(exc)
                    print(f"{gen} {name}: {exc}", file=sys.stderr)
    failures = sum("error" in row for row in rows)
    print(json.dumps(dict(**report, checks=len(rows), failures=failures, rows=rows), allow_nan=False))
    return int(bool(failures))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(dict(version=tantivy.__version__, snapshots=list(reference(tantivy))), allow_nan=False))
    else:
        sys.exit(main())
