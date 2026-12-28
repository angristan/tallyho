"""Optional synthetic differential test against Tantivy 0.26.2. See docs/search/scoring.md#bm25-for-exact-typed-terms."""

import argparse
from datetime import datetime, timedelta
import json
import math
import subprocess
import sys
import tempfile


# Every scalar field gets one value per input number, repeats included.
FIELDS = dict(n=("I64", "integer"), u=("U64", "unsigned"), f=("F64", "float"),
              flag=("Bool", "boolean"), day=("Date", "date"), k=("Keyword", "text"),
              ip=("Ip", "ip_addr"), blob=("Bytes", "bytes"))
SCHEMA = dict(fields=[dict(name=k, kind=kind, multiple=True) for k, (kind, _) in FIELDS.items()]
              + [dict(name="body", kind="Text")])
BATCHES = [
    (dict(single=([1], "blue"), repeat=([1, 1], "red red"), pair=([1, 2], "red"),
          many=([1, 1, 1, 2], "green"), missing=([], "red"), other=([2], "")), []),
    (dict(pair=([2], "blue"), rare=([3], "green"), long=([1] * 43, "green"),
          absent=([], ""), more=([1], "red blue")), []),
    ({}, ["many", "more"]),
    None,  # Rebuild live Tantivy rows to model compact.
]
# Tallyho spelling, Tantivy spelling. Dates are aligned to whole seconds.
TERMS = [
    ("n:1", "n:1"), ("n:3", "n:3"), ("n:4", "n:4"), ("u:1", "u:1"),
    ("f:1.25", "f:1.25"), ("flag:true", "flag:true"),
    ("day:1000", 'day:"1970-01-01T00:00:01Z"'), ("k:Red", "k:Red"),
    ('ip:"2001:db8::1"', 'ip:"2001:db8::1"'), ("blob:01", "blob:AQ=="),
]
QUERIES = TERMS + [(q, q) for q in (
    "n:[1 TO 1]", "n:1 OR body:red", "n:1 OR n:3 OR body:red",
    "n:1^2 AND k:Red", "n:1 OR n:2", "(k:Red OR n:3) AND body:green",
)]


def values(n):
    return dict(n=n, u=n, f=n + 0.25, flag=n == 1, day=n * 1000,
                k=["", "Red", "red", "Blue"][n], ip=f"2001:db8::{n}", blob=[n])


def document(key, row):
    ns, body = row
    fields = [dict(name=k, value={FIELDS[k][0]: dict(value=v)})
              for n in ns for k, v in values(n).items()]
    if body:
        fields.append(dict(name="body", value=dict(Text=dict(value=body))))
    return dict(id=key, stored="", fields=fields)


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def near(label, actual, expected):
    if not math.isclose(actual, expected, rel_tol=2e-5, abs_tol=1e-6):
        raise ValueError(f"{label}: got {actual}, expected {expected}")


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", tokenizer_name="raw", stored=True)
    builder.add_text_field("body")
    for k, (_, method) in FIELDS.items():
        opts = dict(tokenizer_name="raw", index_option="basic") if k == "k" else dict(indexed=True)
        getattr(builder, f"add_{method}_field")(k, fast=True, **opts)
    schema = builder.build()
    live = {}
    for gen, batch in enumerate(BATCHES, 1):
        if gen == 1 or batch is None:
            index = tv.Index(schema)
            writer = index.writer(num_threads=1)
        rows, deletes = batch or (live, [])
        if batch:
            for key in [*deletes, *rows.keys() & live.keys()]:
                writer.delete_documents_by_term("id", key)
            for key in deletes:
                del live[key]
            live.update(rows)
        for key, (ns, body) in rows.items():
            doc = tv.Document(id=key)
            if body:
                doc.add_text("body", body)
            for n in ns:
                for k, value in values(n).items():
                    if k == "day":
                        value = datetime(1970, 1, 1) + timedelta(milliseconds=value)
                    if k == "blob":
                        value = bytes(value)
                    getattr(doc, "add_" + FIELDS[k][1])(k, value)
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        check((gen, "segments"), searcher.num_segments, (1, 2, 2, 1)[gen - 1])
        check((gen, "live"), searcher.num_docs, len(live))
        snapshot = []
        for source, spelling in QUERIES:
            query = index.parse_query(spelling)
            page = searcher.search(query, limit=100)
            hits = {searcher.doc(addr).get_first("id"): score for score, addr in page.hits}
            check((gen, source, "total"), page.count, len(hits))
            if gen == 1 and (source, spelling) in TERMS and source not in ("n:3", "n:4"):
                check(source, set(hits), {"single", "repeat", "pair", "many"})
                for key, score in hits.items():
                    dl = len(live[key][0]) if source == "k:Red" else 1
                    near((source, key), score, math.log(7 / 4.5) * 2.2 / (1.3 + 0.9 * dl / (10 / 6)))
            snapshot.append(hits)
        yield snapshot
        if gen in (3, 4):
            writer.wait_merging_threads()


def run(th, root, snapshots):
    def cli(op, data=None, *args):
        p = subprocess.run([th, op, root, *args], input=json.dumps(data) if data else "",
                           text=True, capture_output=True)
        if p.returncode:
            raise ValueError(f"{gen} {op} {args} {data}: {p.stderr}")
        return json.loads(p.stdout)

    for gen, (batch, snapshot) in enumerate(zip(BATCHES, snapshots, strict=True), 1):
        if batch:
            rows, deletes = batch
            docs = [document(k, row) for k, row in rows.items()]
            result = cli("commit-typed", dict(schema=SCHEMA, documents=docs, deletes=deletes))
        else:
            result = cli("compact")
        check("generation", result, dict(generation=gen))
        for (source, _), expected in zip(QUERIES, snapshot, strict=True):
            label = (gen, source)
            query = cli("parse-index", dict(text=source, options=dict(score_exact=True)))
            query.update(tantivy_stats=True, tantivy_norms=True, limit=100)
            page = cli("search", query)
            check(label, page["total"], len(expected))
            check(label, sorted(h["id"] for h in page["hits"]), sorted(expected))
            for hit, ranked_score in zip(page["hits"], expected.values(), strict=True):
                key = hit["id"]
                near((label, key), hit["score"], expected[key])
                near((label, "order"), hit["score"], ranked_score)
                detail = cli("explain", query, key)
                check((label, key), (detail["matched"], detail["score"]), (True, hit["score"]))
            if source in ("n:1", "k:Red"):
                default = cli("parse-index", dict(text=source))
                constant = cli("search", default)
                check(label, sorted(h["id"] for h in constant["hits"]), sorted(expected))
                check(label, [h["score"] for h in constant["hits"]], [1.0] * len(expected))
        print(f"generation {gen}: {len(snapshot)} queries, {sum(map(len, snapshot))} scores and explanations")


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
        snapshots = json.loads(subprocess.check_output(worker))
        with tempfile.TemporaryDirectory() as root:
            run(args.th, root, snapshots)
