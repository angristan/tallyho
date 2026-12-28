"""Optional synthetic differential test. See docs/testing/conformance.md#compare-typed-fields-with-tantivy."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, UTC
from ipaddress import IPv6Address
import json
import subprocess
import sys
import tempfile


FIELDS = dict(s=("I64", "integer"), u=("U64", "unsigned"), f=("F64", "float"),
              flag=("Bool", "boolean"), day=("Date", "date"), tag=("Keyword", "text"),
              blob=("Bytes", "bytes"), ip=("Ip", "ip_addr"))
SCHEMA = dict(retain_source=True, fields=[dict(name=k, kind=v, multiple=True)
                                          for k, (v, _) in FIELDS.items()])
MIN, MAX, UMAX = -(2**63), 2**63 - 1, 2**64 - 1
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
HIST = dict(interval=1.0, offset=0.25)


def batches():
    def row(i):
        nums = [i, i + 4, i] if i % 2 else [i + 4, i]
        return dict(s=nums, u=[n + 4 for n in nums], f=[n / 2 + 0.25 for n in nums],
                    day=[n * 1000 for n in nums], flag=[n > 0 for n in nums],
                    tag=([f"k{i}", "Blue", "Blue"] if i % 2 else ["Blue", f"k{i}", "Blue", "unique"]),
                    blob=[[0, i + 4], [255], [0, i + 4]],
                    ip=[f"2001:db8::{i + 5}", "2001:db8::f", f"2001:db8::{i + 5}"])

    yield {**{f"d{i}": row(i) for i in range(-4, 4)}, "missing": {},
           "low": dict(s=[MIN], u=[0]), "high": dict(s=[MAX], u=[UMAX])}, []
    yield {"d0": row(9), "d1": {}, "missing": row(6)}, ["d-3", "absent"]


def typed(k, value):
    return {FIELDS[k][0]: dict(value=value)}


def document(key, row):
    return dict(id=key, stored="", fields=[dict(name=k, value=typed(k, v))
                                          for k in FIELDS for v in row.get(k, [])])


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    for k, (_, kind) in FIELDS.items():
        options = dict(tokenizer_name="raw", index_option="basic") if kind == "text" else dict(indexed=True)
        getattr(builder, f"add_{kind}_field")(k, stored=True, fast=True, **options)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for updates, deletes in batches():
        for key in [*deletes, *updates]:
            writer.delete_documents_by_term("id", key)
        for key, row in updates.items():
            doc = tv.Document(id=key)
            for k, values in row.items():
                for v in values:
                    if k == "day":
                        v = EPOCH + timedelta(milliseconds=v)
                    if k == "blob":
                        v = bytes(v)
                    getattr(doc, "add_" + FIELDS[k][1])(k, v)
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        all_docs = tv.Query.all_query()

        def hits(query, **options):
            result = searcher.search(query, limit=100, **options)
            if result.count != len(result.hits):
                raise ValueError("incomplete reference page")
            return [searcher.doc(addr) for _, addr in result.hits]

        docs = {}
        for doc in hits(all_docs):
            key = doc.get_first("id")
            if key in docs:
                raise ValueError(f"duplicate {key}")
            row = doc.to_dict()
            del row["id"]
            if "day" in row:
                row["day"] = [(v - EPOCH) // timedelta(milliseconds=1) for v in row["day"]]
            if "blob" in row:
                row["blob"] = list(map(list, row["blob"]))
            docs[key] = row
        ranges, sorts, aggs = [], {}, {}
        for k, lo, hi in [("s", MIN, MIN), ("s", MAX, MAX), ("u", 0, 0), ("u", UMAX, UMAX),
                          ("s", -1, 1), ("u", 3, 5), ("f", -0.25, 0.75),
                          ("day", -1000, 1000), ("flag", True, True)]:
            kind = getattr(tv.FieldType, FIELDS[k][1].title())
            bounds = [EPOCH + timedelta(milliseconds=v) if k == "day" else v for v in (lo, hi)]
            query = (tv.Query.term_query(index.schema, k, True) if k == "flag" else
                     tv.Query.range_query(index.schema, k, kind, *bounds))
            ranges.append([k, lo, hi, sorted(d.get_first("id") for d in hits(query))])
        for k in ("s", "u", "f", "tag"):
            sorts[k] = [[d.get_first("id") for d in hits(all_docs, order_by_field=k, order=order)]
                        for order in (tv.Order.Asc, tv.Order.Desc)]
        for kind, k, params in [("terms", k, dict(size=100)) for k in ("s", "u", "f", "tag")] + [
                ("value_count", "ip", {}), ("terms", "ip", dict(size=100)),
                ("value_count", "blob", {}), ("terms", "blob", dict(size=100)),
                ("stats", "f", {}), ("histogram", "f", HIST)]:
            spec = {"a": {kind: dict(field=k, **params)}}
            aggs[kind + "/" + k] = searcher.aggregate(all_docs, spec)["a"]
        blue = tv.Query.term_query(index.schema, "tag", "Blue")
        for k in ("s", "u"):
            aggs["stats/" + k] = searcher.aggregate(blue, {"a": {"stats": dict(field=k)}})["a"]
        unique = tv.Query.term_query(index.schema, "tag", "unique")
        spec = {"a": {"histogram": dict(field="f", **HIST)}}
        aggs["filtered"] = searcher.aggregate(unique, spec)["a"]
        yield dict(docs=docs, ranges=ranges, sorts=sorts, aggs=aggs)
    writer.wait_merging_threads()


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def run(th, root, snapshots):
    def cli(op, data=None, *args):
        cmd = [th, op, *([] if op == "typed-range" else [root]), *args]
        proc = subprocess.run(cmd, input=json.dumps(data) if data else "", text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{cmd}: {proc.stderr}")
        return json.loads(proc.stdout)

    live = {}
    for generation, ((updates, deletes), ref) in enumerate(zip(batches(), snapshots, strict=True), 1):
        for key in deletes:
            live.pop(key, None)
        live.update(updates)

        check("stored Tantivy", ref["docs"], live)
        batch = dict(schema=SCHEMA, documents=[document(k, v) for k, v in updates.items()], deletes=deletes)
        check("commit", cli("commit-typed", batch), dict(generation=generation))

        def search(**kwargs):
            page = cli("search", dict(limit=100, **kwargs))
            check("generation", page["generation"], generation)
            check("total", page["total"], len(page["hits"]))
            return [hit["id"] for hit in page["hits"]]

        check("live", sorted(search()), sorted(live))
        for key, row in ref["docs"].items():
            check(key, cli("get-typed", None, key), document(key, row))
            for k in FIELDS:
                values = [typed(k, v) for v in row.get(k, [])]
                if k == "tag":
                    values = [typed(k, v) for v in dict.fromkeys(row.get(k, []))]
                check((key, k), cli("fast-values", dict(id=key, field=k)), values)
        for k, lo, hi, ids in ref["ranges"]:
            clause = cli("typed-range", dict(schema=SCHEMA, field=k, lower=typed(k, lo), upper=typed(k, hi)))
            check((k, lo, hi), sorted(search(clauses=[clause])), ids)

        for k, orders in ref["sorts"].items():
            for ascending, expected in zip((True, False), orders, strict=True):
                if k == "tag":
                    keys = [dict(kind="keyword", field=k, ascending=ascending)]
                    page = cli("search-sorted", dict(query=dict(limit=100), keys=keys))
                    actual = [hit["id"] for hit in page["hits"]]
                else:
                    actual = search(sort=k, ascending=ascending)
                for engine, ids, select in (("Tantivy", expected, lambda vs: vs[0]),
                                            ("th", actual, min if ascending else max)):
                    check((engine, k, "membership"), sorted(ids), sorted(live))

                    def rank(key):
                        values = live[key].get(k)
                        if not values:
                            return (True, 0)
                        value = select(values)
                        if k == "tag":
                            return (False, value)
                        return (False, value if ascending else -value)

                    ranks = list(map(rank, ids))
                    if k == "tag" and not ascending:
                        present = [v for missing, v in ranks if not missing]
                        ordered = [(False, v) for v in sorted(present, reverse=True)]
                        ordered += [(True, 0)] * (len(ranks) - len(present))
                    else:
                        ordered = sorted(ranks)
                    check((engine, k, ascending), ranks, ordered)

                key = dict(field=k, ascending=ascending, mode="first")
                if k == "tag":
                    key["kind"] = "keyword"
                page = cli("search-sorted", dict(query=dict(limit=100), keys=[key]))
                first = [hit["id"] for hit in page["hits"]]
                check("first generation", page["generation"], generation)
                check("first total", page["total"], len(live))
                check((k, "first membership"), sorted(first), sorted(expected))
                # Equal first values (including missing fields) can have different ID orders.
                def first_values(ids):
                    return [live[i].get(k, [None])[0] for i in ids]

                check((k, "first", ascending), first_values(first), first_values(expected))

        def aggregate(kind, field, query=None, **params):
            level = dict(kind=kind, field=field, **params)
            return cli("typed-aggregate", dict(query=query or {}, aggregation=dict(levels=[level])))

        aggs = ref["aggs"]
        for k, encode in (("ip", IPv6Address), ("blob", bytes)):
            groups = [[encode(v) for v in row.get(k, [])] for row in ref["docs"].values()]
            values = [v for group in groups for v in group]
            stats = cli("fast-stats", dict(field=k))
            decode = str if k == "ip" else list
            check(("fast-stats", k), stats, dict(
                documents=len(groups), missing=groups.count([]), count=len(values),
                cardinality=len(set(values)), max_per_document=max(map(len, groups)),
                min=typed(k, decode(min(values))), max=typed(k, decode(max(values)))))
            counts = Counter(v for group in groups for v in set(group))
            expected = {(("6" + v.packed.hex()) if k == "ip" else v.hex()): n for v, n in counts.items()}
            rows = aggregate("terms", k, size=100)
            check(("terms", k), sorted((b["path"][0], b["count"]) for b in rows), sorted(expected.items()))
            # Tantivy 0.26.2 exposes stored bytes but returns empty byte aggregations.
            check(("value_count", k), aggs["value_count/" + k]["value"], stats["count"] if k == "ip" else 0)
            buckets = aggs["terms/" + k]["buckets"]
            check(("Tantivy terms", k), sorted((b["key"], b["doc_count"]) for b in buckets),
                  sorted((str(v), n) for v, n in counts.items()) if k == "ip" else [])

        for k in ("s", "u", "f", "tag"):
            terms = aggs["terms/" + k]
            check(k, terms["sum_other_doc_count"], 0)
            expected = sorted((b["key"], b["doc_count"]) for b in terms["buckets"])
            if k == "tag":
                rows = aggregate("terms", k, size=100)
                check(k, sorted((b["path"][0], b["count"]) for b in rows), expected)
            else:
                rows = cli("numeric-buckets", dict(buckets=dict(field=k)))
                check(k, rows, [dict(key=typed(k, v), count=n) for v, n in expected])

        for k, suffix in (("s", ""), ("u", "_u64"), ("f", "_f64")):
            query = {} if k == "f" else dict(tags=[dict(name="tag", value="Blue")])
            stats, = aggregate("stats", k, query)
            check("stats/" + k, dict(count=stats["count"], sum=stats["sum"], avg=stats["avg"],
                                     min=stats["min" + suffix], max=stats["max" + suffix]),
                  aggs["stats/" + k])

        def histogram(query, **options):
            rows = cli("numeric-buckets", dict(query=query, buckets=dict(field="f", **HIST, **options)))
            return [(b["key"]["F64"]["value"], b["count"]) for b in rows]

        def occupied(name):
            return [(b["key"], b["doc_count"]) for b in aggs[name]["buckets"] if b["doc_count"]]

        check("filtered histogram", histogram(dict(tags=[dict(name="tag", value="unique")])),
              occupied("filtered"))
        bins = [[(v - 0.25) // 1 + 0.25 for v in row.get("f", [])] for row in live.values()]
        occurrences = Counter(v for values in bins for v in values)
        documents = Counter(v for values in bins for v in set(values))
        check("Tantivy histogram", occupied("histogram/f"), sorted(occurrences.items()))
        check("th histogram", histogram({}), sorted(documents.items()))
        check("value histogram", histogram({}, count_values=True), occupied("histogram/f"))
        print(f"generation {generation}: {len(live)} live; sort: first and default min/max; "
              f"histogram: {occurrences.total()} values, {documents.total()} document-bin pairs")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(list(reference(tantivy)), allow_nan=False))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("th")
        parser.add_argument("--binding", required=True, help="trusted site-packages directory")
        args = parser.parse_args()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
        with tempfile.TemporaryDirectory() as root:
            run(args.th, root, json.loads(subprocess.check_output(worker)))
