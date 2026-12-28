"""Optional differential test for composite pages. See docs/aggregation/composite.md."""

import argparse
import datetime
import json
import subprocess
import sys
import tempfile


DAY = 86_400_000
KINDS = dict(tag="Keyword", n="I64", amount="I64", price="F64", at="Date", flag="Bool", u="U64")


def doc(key, tags, numbers, amount, price, day, flag, u):
    return dict(id=key, tag=tags, n=numbers, amount=[amount], price=[price],
                at=[] if day is None else [day * DAY], flag=[flag], u=[u])


# Each document has distinct values and falls only once in each bin. Native
# tests cover repeated values, which the binding counts once per occurrence.
DOCS = [
    doc("a", ["blue", "red"], [-7, 10], 2, -2.25, 18261, False, 10),
    doc("b", ["blue"], [10], 3, 10.25, 18262, True, 2),
    doc("c", ["red", 'a":b'], [2, 10], 5, 1.5, 18264, True, 100),
    doc("d", ["red"], [], 7, 0.0, None, False, 10),
    doc("e", [], [2], 11, 0.75, 18294, True, 100),
    doc("f", [], [], 13, -2.25, 18628, False, 2),
]


def cases():
    tag = dict(kind="terms", field="tag", missing_bucket=True)
    number = dict(kind="terms", field="n", order="desc", missing_bucket=True)
    hist = dict(kind="histogram", field="n", interval=2.5, missing_bucket=True)
    date = dict(kind="date_histogram", field="at", missing_bucket=True)
    yield "mixed", [tag, number], 2
    yield "required", [dict(tag, missing_bucket=False), dict(number, missing_bucket=False)], 3
    yield "missing", [dict(number, missing_order="first"), dict(tag, missing_order="last")], 1
    yield "histogram", [hist, dict(tag, order="desc")], 3
    yield "fractional", [dict(hist, field="price", order="desc"), number], 2
    yield "fixed", [dict(date, fixed_interval=2 * DAY), tag], 2
    # Avoid an exact final page ending on a descending missing calendar
    # value: 0.26.2 can repeat page one from that cursor.
    for unit in ("week", "month", "year"):
        yield unit, [dict(date, calendar_interval=unit, order="desc"), hist, tag], 7
    for field in ("flag", "u", "price", "at", "n"):
        yield field, [dict(kind="terms", field=field)], 1


def reference(tv):
    builder = tv.SchemaBuilder()
    types = dict(I64="integer", U64="unsigned", F64="float", Date="date", Bool="boolean", Keyword="text")
    for field, kind in KINDS.items():
        opts = dict(tokenizer_name="raw") if kind == "Keyword" else {}
        getattr(builder, f"add_{types[kind]}_field")(field, fast=True, **opts)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for row in DOCS:
        item = tv.Document()
        for field, kind in KINDS.items():
            for value in row[field]:
                if kind == "Date":
                    value = datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=value)
                getattr(item, f"add_{types[kind]}")(field, value)
        writer.add_document(item)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()
    for name, sources, size in cases():
        names = [f"part{i}" for i in range(len(sources))]
        spec = dict(size=size, sources=[])
        for key, source in zip(names, sources, strict=True):
            opts = source.copy()
            kind = opts.pop("kind")
            if "fixed_interval" in opts:
                opts["fixed_interval"] = f"{opts['fixed_interval'] // DAY}d"
            spec["sources"].append({key: {kind: opts}})
        for page in range(32):
            agg = dict(composite=spec, aggs=dict(total=dict(sum=dict(field="amount"))))
            result = searcher.aggregate(tv.Query.all_query(), {"groups": agg})["groups"]
            buckets = [([b["key"][k] for k in names], b["doc_count"], b["total"]["value"])
                       for b in result["buckets"]]
            cursor = [result["after_key"][k] for k in names] if "after_key" in result else []
            yield name, page, sources, size, buckets, cursor
            if not cursor:
                break
            spec["after"] = result["after_key"]
        else:
            raise ValueError(f"{name}: binding cursor did not terminate")


def typed():
    fields = [dict(name=f, kind=k, multiple=True) for f, k in KINDS.items()]
    docs = [dict(id=d["id"], fields=[dict(name=f, value={k: dict(value=v)})
                                    for f, k in KINDS.items() for v in d[f]]) for d in DOCS]
    return dict(schema=dict(fields=fields), documents=docs)


def decode(token):
    kind, value = token.split(":", 1)
    if kind == "str":
        return value
    if kind == "dt":
        return int(value) // 1_000_000
    if kind == "null":
        return None
    return json.loads(value)


def compare(rows, expected, cursor):
    after = []
    if cursor:
        meta, *rows = rows
        assert meta["path"][:2] == ["groups", "after_key"] and meta["count"] == 0
        after = json.loads(meta["path"][2])
        assert after == cursor, (after, cursor)
    assert len(rows) == 2 * len(expected), (rows, expected)
    for group, metric, want in zip(rows[::2], rows[1::2], expected, strict=True):
        assert group["path"][0] == "groups" and len(group["path"]) == 2
        assert metric["path"] == group["path"] + ["total", "amount"]
        got = [[decode(x) for x in json.loads(group["path"][1])], group["count"], metric["sum"]]
        assert got == want, (got, want)
    return after


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    args = parser.parse_args()
    worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
    version, pages = json.loads(subprocess.check_output(worker))
    with tempfile.TemporaryDirectory() as root:
        def cli(op, data):
            p = subprocess.run([args.th, op, root], input=json.dumps(data), text=True, capture_output=True)
            if p.returncode:
                raise ValueError(f"{op} exited {p.returncode}: {p.stderr.strip()}")
            return json.loads(p.stdout)

        cli("commit-typed", typed())
        for source in [dict(kind="terms", field="tag", script="unsupported"),
                       dict(kind="terms", field="tag", order="count_desc"),
                       dict(kind="histogram", field="n", interval=5, offset=1),
                       dict(kind="date_histogram", field="at", calendar_interval="day")]:
            spec = dict(name="bad", level=dict(kind="composite", size=2), sources=[source])
            try:
                cli("aggregate-tree", dict(tree=dict(specs=[spec])))
            except ValueError:
                continue
            raise ValueError(f"accepted invalid source {source}")
        after = []
        for name, page, sources, size, expected, cursor in pages:
            groups = dict(name="groups", sources=sources, level=dict(kind="composite", size=size))
            if page:
                groups["after"] = after
            total = dict(name="total", parent=0, level=dict(kind="sum", field="amount"))
            request = dict(query=dict(limit=0), tree=dict(specs=[groups, total]))
            try:
                rows = cli("aggregate-tree", request)
                after = compare(rows, expected, cursor)
                assert cli("multi-collect", request)["tree"] == rows
            except Exception as exc:
                raise ValueError(f"{name} page {page}: {exc}") from exc
    print(json.dumps(dict(version=version, cases=len(list(cases())), pages=len(pages),
                          buckets=sum(len(p[4]) for p in pages))))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps([tantivy.__version__, list(reference(tantivy))], allow_nan=False))
    else:
        main()
