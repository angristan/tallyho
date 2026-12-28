"""Synthetic differential test for IpMapped. See docs/fields/schema.md#ipv4-and-ipv6-compatibility."""

import argparse
from collections import Counter
from ipaddress import IPv6Address, ip_address
from itertools import product
import json
import subprocess
import sys
import tempfile


SCHEMA = dict(fields=[dict(name="ip", kind="IpMapped", multiple=True)])
ROWS = {
    "missing": [], "zero": ["::"], "lo": ["::1"], "compatible": ["::192.0.2.1"],
    "before": ["::fffe:ffff:ffff"], "first": ["0.0.0.0"],
    "v4": ["192.0.2.1"], "dotted": ["::ffff:192.0.2.1"], "hex": ["0:0:0:0:0:FFFF:C000:0201"],
    "repeat": ["192.0.2.2", "::ffff:c000:201", "192.0.2.1", "::1"],
    "last": ["255.255.255.255"], "after": ["::1:0:0:0"],
    "native": ["2001:db8::1"], "max": ["ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"],
}
TERMS = ["192.0.2.1", "::ffff:192.0.2.1", "::ffff:c000:201", "::192.0.2.1", "::1"]


def mapped(text):
    ip = ip_address(text)
    return ip if ip.version == 6 else IPv6Address("::ffff:" + text)


def ranges():
    for lo, hi in [(None, "0.0.0.0"), ("255.255.255.255", None),
                   ("0.0.0.0", "255.255.255.255"), ("192.0.2.1", "::ffff:c000:201"),
                   ("::1", "192.0.2.1"), ("192.0.2.1", "2001:db8::1")]:
        for left, right in product([True, False], repeat=2):
            if (lo is not None or left) and (hi is not None or right):
                yield lo, hi, left, right


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    builder.add_ip_addr_field("ip", indexed=True, fast=True, stored=True)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for name, addresses in ROWS.items():
        doc = tv.Document(id=name)
        for value in addresses:
            doc.add_ip_addr("ip", value)
        writer.add_document(doc)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()

    def docs(query):
        page = searcher.search(query, limit=100)
        check(query, page.count, len(page.hits))
        return [searcher.doc(addr) for _, addr in page.hits]

    def ids(query):
        return sorted(d.get_first("id") for d in docs(query))

    all_docs = tv.Query.all_query()
    stored = {d.get_first("id"): d.to_dict().get("ip", []) for d in docs(all_docs)}
    exact = {v: ids(index.parse_query(f'ip:"{v}"')) for v in TERMS}
    bounds = []
    for lo, hi, left, right in ranges():
        results = [ids(tv.Query.range_query(index.schema, "ip", tv.FieldType.IpAddr, lo, hi,
                                            include_lower=left, include_upper=right, use_inverted_index=inverted))
                   for inverted in (True, False)]
        check((lo, hi, left, right), results[0], results[1])
        bounds.append(results[0])
    aggs = searcher.aggregate(all_docs, {
        "terms": {"terms": {"field": "ip", "size": 100}},
        "count": {"value_count": {"field": "ip"}},
        **{order: {"composite": dict(size=100, sources=[{"host": {"terms": dict(field="ip", order=order)}}])}
           for order in ("asc", "desc")},
    })
    return dict(stored=stored, exact=exact, bounds=bounds, aggs=aggs)


def typed(v):
    return {"Ip": dict(value=v)}


def run(th, root, ref):
    def cli(op, data=None, *args):
        path = [] if op in ("typed-range", "typed-fast-range") else [root]
        proc = subprocess.run([th, op, *path, *args], input=json.dumps(data) if data is not None else "",
                              text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{op}: {proc.stderr}")
        return json.loads(proc.stdout)

    def ids(query):
        page = cli("search", {**query, "limit": 100})
        check(query, page["total"], len(page["hits"]))
        return sorted(h["id"] for h in page["hits"])

    # Exercise both ingest APIs and merge a replacement and a deletion.
    docs = [dict(id=k, fields=[dict(name="ip", value=typed(v)) for v in vs])
            for k, vs in ROWS.items() if k != "repeat"]
    docs.append(dict(id="deleted", fields=[dict(name="ip", value=typed("192.0.2.1"))]))
    check("commit-typed", cli("commit-typed", dict(schema=SCHEMA, documents=docs)), dict(generation=1))
    imports = [dict(id=k, source=json.dumps(dict(ip=ROWS[k]))) for k in ("v4", "repeat")]
    check("import-json", cli("import-json", dict(schema=SCHEMA, documents=imports, deletes=["deleted"])),
          dict(generation=2))
    values = {k: list(map(mapped, vs)) for k, vs in ROWS.items()}
    terms = Counter(v for group in values.values() for v in set(group))
    occurrences = Counter(v for group in values.values() for v in group)
    buckets = ref["aggs"]["terms"]["buckets"]
    check("Tantivy terms", sorted((mapped(b["key"]), b["doc_count"]) for b in buckets), sorted(terms.items()))
    for generation in (2, 3):
        if generation == 3:
            check("compact", cli("compact"), dict(generation=3))
        check("verify", cli("verify")["documents"], len(ROWS))
        check("schema", cli("schema")["fields"][0]["kind"], "IpMapped")
        check("live", ids({}), sorted(ROWS))
        for name, addresses in ref["stored"].items():
            expected = [typed(v) for v in addresses]
            doc = cli("get-typed", None, name)
            check(name, [f["value"] for f in doc["fields"]], expected)
            check(name, cli("fast-values", dict(field="ip", id=name)), expected)
        for v, expected in ref["exact"].items():
            check(v, ids(cli("parse-index", dict(text=f'ip:"{v}"'))), expected)
        for bounds, expected in zip(ranges(), ref["bounds"], strict=True):
            lo, hi, left, right = bounds
            request = dict(schema=SCHEMA, field="ip", include_lower=left, include_upper=right)
            if lo is not None:
                request["lower"] = typed(lo)
            if hi is not None:
                request["upper"] = typed(hi)
            for op in ("typed-range", "typed-fast-range"):
                check((op, bounds), ids(dict(clauses=[cli(op, request)])), expected)
        level = dict(kind="terms", field="ip", order="key_asc", size=100)
        rows = cli("typed-aggregate", dict(aggregation=dict(levels=[level])))
        check("terms", [(b["path"][0], b["count"]) for b in rows],
              [("6" + v.packed.hex(), n) for v, n in sorted(terms.items())])
        stats = cli("fast-stats", dict(field="ip"))
        check("count", stats["count"], ref["aggs"]["count"]["value"])
        check("cardinality", stats["cardinality"], len(terms))
        check("minimum", stats["min"], typed("::"))
        check("maximum", stats["max"], typed(ROWS["max"][0]))
        for order in ("asc", "desc"):
            source = dict(kind="terms", field="ip", order=order)
            spec = dict(name="ips", level=dict(kind="composite", size=100), sources=[source])
            groups = cli("aggregate-tree", dict(tree=dict(specs=[spec])))
            # Tantivy counts duplicate occurrences in composite buckets; Tallyho counts documents.
            expected = [mapped(b["key"]["host"]) for b in ref["aggs"][order]["buckets"]]
            actual = [mapped(json.loads(b["path"][1])[0].removeprefix("ip:")) for b in groups]
            check(("composite", order), actual, expected)
            check("Tantivy composite counts", [b["doc_count"] for b in ref["aggs"][order]["buckets"]],
                  [occurrences[v] for v in expected])
            check("Tallyho composite counts", [b["count"] for b in groups], [terms[v] for v in expected])
            # The Python binding rejects order_by_field on an IP fast field.
            asc = order == "asc"
            key = dict(kind="keyword", field="ip", ascending=asc)
            page = cli("search-sorted", dict(query=dict(limit=100), keys=[key]))
            names = [h["id"] for h in page["hits"]]
            check("sorted IDs", sorted(names), sorted(ROWS))
            select = min if asc else max
            ranked = [select(values[k]) if values[k] else None for k in names]
            check("IP order", ranked, sorted([select(v) for v in values.values() if v], reverse=not asc) + [None])
        print(f"generation {generation}: {len(ROWS)} documents, {len(terms)} IP keys, "
              f"{len(TERMS)} exact queries, {len(ref['bounds'])} ranges on both paths")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(reference(tantivy), allow_nan=False))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("th")
        parser.add_argument("--binding", required=True, help="trusted site-packages directory")
        args = parser.parse_args()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
        with tempfile.TemporaryDirectory() as root:
            run(args.th, root, json.loads(subprocess.check_output(worker)))
