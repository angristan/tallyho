"""Optional synthetic fast-only range comparison. See docs/testing/conformance.md#compare-fast-only-ranges-with-tantivy."""

import argparse
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from itertools import product
import json
import struct
import subprocess
import sys
import tempfile


# Field, Tallyho kind, binding method suffix, five values in increasing order.
FIELDS = {
    "s": ("I64", "integer", [-(2**63), -1, 0, 1, 2**63 - 1]),
    "u": ("U64", "unsigned", [0, 2**63 - 1, 2**63, 2**63 + 1, 2**64 - 1]),
    "f": ("F64", "float", [-10.5, -0.25, 0.0, 0.25, 10.5]),
    "day": ("Date", "date", [-2000, -1000, 0, 1000, 2000]),
    "v4": ("Ip", "ip_addr", ["0.0.0.0", "192.0.2.9", "192.0.2.10", "192.0.2.11", "255.255.255.255"]),
    "v6": ("Ip", "ip_addr", ["::", "2001:db8::f", "2001:db8::10", "2001:db8::11",
                             "ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"]),
}
ROWS = {**{f"d{i}": [i] for i in range(5)}, "repeat": [4, 2, 2, 0], "gap": [4, 0], "missing": []}
PROBES = {
    "flag": ("boolean", [False, True]),
    "zero": ("float", [-0.0, 0.0]),
    "ms": ("date", [-1000, -1, 0, 1, 999, 1000]),
    "mixed": ("ip_addr", ["::1", "0.0.0.0", "::ffff:0:0"]),
}


def cases(values):
    first, a, mid, b, last = values
    for left, right in product((True, False), repeat=2):
        yield a, b, left, right
    for closed in (True, False):
        yield mid, None, closed, True
        yield None, mid, True, closed
    for x in (first, mid, last):
        yield x, x, True, True
    yield mid, mid, False, True
    yield first, last, True, True


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    methods = {k: method for k, (_, method, _) in FIELDS.items()}
    methods.update({k: method for k, (method, _) in PROBES.items()})
    for field, method in methods.items():
        getattr(builder, f"add_{method}_field")(field, fast=True, indexed=False, stored=False)

    def convert(field, value):
        if methods[field] == "date" and value is not None:
            return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=value)
        return value

    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for name, positions in ROWS.items():
        doc = tv.Document(id=name)
        for field, (_, method, values) in FIELDS.items():
            for i in positions:
                getattr(doc, "add_" + method)(field, convert(field, values[i]))
        writer.add_document(doc)
    for field, (method, values) in PROBES.items():
        for i, value in enumerate(values):
            doc = tv.Document(id=f"{field}{i}")
            getattr(doc, "add_" + method)(field, convert(field, value))
            writer.add_document(doc)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()

    def query(field, lo, hi, left=True, right=True):
        method = methods[field]
        kind = tv.FieldType.IpAddr if method == "ip_addr" else getattr(tv.FieldType, method.title())
        return tv.Query.range_query(index.schema, field, kind, convert(field, lo), convert(field, hi),
                                    include_lower=left, include_upper=right, use_inverted_index=False)

    def hits(*args):
        page = searcher.search(query(*args), limit=100)
        check(args, page.count, len(page.hits))
        return sorted(searcher.doc(addr).get_first("id") for _, addr in page.hits)

    for args, reason in [(("flag", False, True), "Boolean"), (("s", None, None), "At least one"),
                         (("s", None, 1, False), "include_lower"), (("s", 1, None, True, False), "include_upper")]:
        try:
            query(*args)
        except ValueError as exc:
            if reason not in str(exc):
                raise
        else:
            raise ValueError(f"unexpectedly accepted {args}")

    check("negative zero", hits("zero", -0.0, -0.0), ["zero0"])
    check("positive zero", hits("zero", 0.0, 0.0), ["zero1"])
    check("epoch", hits("ms", 0, 0), ["ms1", "ms2", "ms3", "ms4"])
    check("millisecond", hits("ms", 1, 1), [])
    check("mapped IPv4", hits("mixed", "0.0.0.0", "0.0.0.0"), ["mixed1", "mixed2"])
    check("mixed order", hits("mixed", None, "0.0.0.0"), ["mixed0", "mixed1", "mixed2"])

    results = []
    for field, (_, _, values) in FIELDS.items():
        check((field, "reversed"), hits(field, values[-1], values[0]), [])
        outside = sorted(set(ROWS) - {"missing"}) if field == "v6" else []
        check((field, "above"), hits(field, values[-1], None, False), outside)
        check((field, "below"), hits(field, None, values[0], True, False), outside)
        for lo, hi, left, right in cases(values):
            # The fixture is ordered by value, including the packed IP addresses.
            start = 0 if lo is None else values.index(lo) + int(not left)
            stop = len(values) if hi is None else values.index(hi) + int(right)
            allowed = set(range(start, stop))
            args = field, lo, hi, left, right
            ids = hits(*args)
            check(args, ids, sorted(k for k, positions in ROWS.items() if allowed.intersection(positions)))
            results.append([*args, ids])
    return results


def key(kind, value):
    if kind == "Ip":
        addr = ip_address(value)
        return str(addr.version) + addr.packed.hex()
    if kind == "U64":
        return value - 2**63
    if kind == "F64":
        magnitude, = struct.unpack(">Q", struct.pack(">d", abs(value)))
        return -magnitude if value < 0 else magnitude
    return value


def compare(th, root, results):
    def cli(op, data):
        proc = subprocess.run([th, op, root], input=json.dumps(data), text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{op}: {proc.stderr}")
        return json.loads(proc.stdout)

    schema = dict(fields=[dict(name=k, kind=kind, multiple=True, fast=True, indexed=False, stored=False)
                          for k, (kind, _, _) in FIELDS.items()])
    documents = []
    for name, positions in ROWS.items():
        fields = [dict(name=k, value={kind: dict(value=values[i])})
                  for k, (kind, _, values) in FIELDS.items() for i in positions]
        documents.append(dict(id=name, fields=fields))
    check("commit", cli("commit-typed", dict(schema=schema, documents=documents, deletes=[])), dict(generation=1))
    for field, lo, hi, left, right, expected in results:
        kind = FIELDS[field][0]
        op, low, high = ("fast_tag_range", "lower", "upper") if kind == "Ip" else ("fast_number_range", "low", "high")
        clause = dict(kind=op, field=field, include_lower=left, include_upper=right)
        for name, bound in ((low, lo), (high, hi)):
            if bound is not None:
                clause[name] = key(kind, bound)
        page = cli("search", dict(limit=100, clauses=[clause]))
        check(clause, page["generation"], 1)
        check(clause, page["total"], len(expected))
        check(clause, sorted(hit["id"] for hit in page["hits"]), expected)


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
        print(f"Tantivy 0.26.2: {len(results)} fast-only ranges plus binding-specific probes passed")
        if args.th:
            with tempfile.TemporaryDirectory() as root:
                compare(args.th, root, results)
            print(f"Tallyho: {len(results)} ranges matched Tantivy")
