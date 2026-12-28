"""Synthetic JSON projections and phrase controls. See docs/fields/json-compatibility.md."""

import argparse
from datetime import datetime, timezone
import json
import math
import subprocess
import sys
import tempfile


ROWS = {
    "before": {"event.at": "1969-12-31T23:59:59.500Z", "event.text": "red fox"},
    "epoch": {"event": {"at": "1970-01-01T00:00:00Z", "text": "red quick fox"}},
    "offset": {"event": {"at": "1970-01-01T01:00:00.250+01:00", "text": "fox red"}},
    "next": {"event.at": "1970-01-01T00:00:01Z", "event.text": ["red", "fox"]},
    "after": {"event.at": "1970-01-01T00:00:02.500Z", "event.text": "red red fox red"},
    "plain": {"event.at": "1970-01-01", "event.text": ["red", "blue", "fox"]},
    "empty": {"event.at": None},
    "missing": {},
}
PATH = dict(field="meta", keys=["event", "at"], kind="Date")
AT = 'meta:["event","at"]'
QUERIES = {
    "meta.event.text:red": 'meta:["event","text"]@term:"red"',
    'meta.event.text:"red fox"': 'meta:["event","text"]@text:"red fox"',
    "meta.event.at:1970": AT + '@term:"1970"',
    'meta.event.at:"1970-01-01T00:00:00Z"': AT + "@date:1970-01-01T00:00:00Z",
    'meta.event.at:"1970-01-01T00:00:01.600Z"': AT + "@date:1970-01-01T00:00:01.600Z",
    'meta.event.at:"1969-12-31T23:59:59.500Z"': AT + "@date:1969-12-31T23:59:59.500Z",
}
ALL_DATES = "[1969-12-31T23:59:59Z TO 1970-01-01T00:00:03Z]"
for interval in ("[1970-01-01T00:00:00Z TO 1970-01-01T00:00:00Z]",
                 "{1970-01-01T00:00:00Z TO 1970-01-01T00:00:01Z}",
                 "[1970-01-01T00:00:00.100Z TO 1970-01-01T00:00:00.700Z]",
                 ALL_DATES):
    QUERIES["meta.event.at:" + interval] = AT + "@date:" + interval


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def millis(iso):
    delta = datetime.fromisoformat(iso) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1000 + delta.microseconds // 1000


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, fast=True, tokenizer_name="raw")
    builder.add_json_field("meta", fast=True, expand_dots_enabled=True)
    builder.add_text_field("mirror")
    schema = builder.build()
    index = tv.Index(schema)
    writer = index.writer(num_threads=1)
    for key, row in ROWS.items():
        doc = tv.Document(id=key)
        doc.add_json("meta", json.dumps(row))
        text = row.get("event.text", row.get("event", {}).get("text", []))
        for value in [text] if isinstance(text, str) else text:
            doc.add_text("mirror", value)
        writer.add_document(doc)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()

    def ids(q, **kwargs):
        page = searcher.search(q, limit=100, **kwargs)
        result = [searcher.doc(addr).get_first("id") for _, addr in page.hits]
        check("Tantivy count", page.count, len(set(result)))
        return result

    queries = {th: sorted(ids(index.parse_query(q))) for q, th in QUERIES.items()}
    check("date terms", queries[AT + "@date:1970-01-01T00:00:00Z"], ["before", "epoch", "offset"])
    check("plain date", queries[AT + '@term:"1970"'], ["plain"])
    all_dates = index.parse_query("meta.event.at:" + ALL_DATES)
    agg = searcher.aggregate(all_dates, {
        "terms": {"terms": {"field": "meta.event.at"}},
        "stats": {"stats": {"field": "meta.event.at"}},
        "time": {"date_histogram": {"field": "meta.event.at", "fixed_interval": "1s"}},
    })
    terms = {str(millis(b["key"])): b["doc_count"] for b in agg["terms"]["buckets"]}
    stats = {k: v if k == "count" else v / 1_000_000 for k, v in agg["stats"].items()}
    check("dates", stats["count"], 5)
    histogram = {str(int(b["key"])): b["doc_count"] for b in agg["time"]["buckets"]}
    # Searcher.search(order_by_field=...) accepts declared fields only.
    options = dict(sort=[{"meta.event.at": "asc"}], size=10, docvalue_fields=["id"])
    hits = searcher.aggregate(all_dates, {"best": {"top_hits": options}})["best"]["hits"]
    ordered = [h["docvalue_fields"]["id"][0] for h in hits]
    check("Tantivy sort", ordered, ["before", "epoch", "offset", "next", "after"])
    exact = queries['meta:["event","text"]@text:"red fox"']
    for slop in (1, 2):
        query = index.parse_query(f'meta.event.text:"red fox"~{slop}')
        check("JSON parser slop", sorted(ids(query)), exact)
        check("JSON parser debug", "slop: 0" in str(query), True)
    for name in ("meta", "meta.event.text"):
        try:
            tv.Query.phrase_query(schema, name, ["red", "fox"], slop=2)
        except ValueError:
            continue
        raise ValueError(f"Revisit direct JSON slop support on {name}")
    # Query.explain exposes the actual phrase frequency on the text field.
    # Parse a JSON phrase at slop zero to anchor the path and its scoring.
    controls = []
    for phrase in ("red fox", "red red", "red fox red"):
        for slop in (0, 1, 2, 3):
            query = (tv.Query.phrase_query(schema, "mirror", phrase.split(), slop=slop)
                     if slop else index.parse_query(f'meta.event.text:"{phrase}"'))
            hits = {}
            page = searcher.search(query, limit=100)
            for score, addr in page.hits:
                details = json.loads(query.explain(searcher, addr).to_json())
                freq = details["details"][0]["details"][2]["details"][0]
                if not freq["description"].startswith("freq,"):
                    raise ValueError(freq)
                hits[searcher.doc(addr).get_first("id")] = [score, freq["value"]]
            check("phrase count", page.count, len(hits))
            controls.append([phrase, slop, hits])
    check("gap and array", sorted(controls[1][2]), ["after", "before", "epoch", "next"])
    return queries, terms, stats, histogram, ordered, controls


def compare(th, root, queries, terms, stats, histogram, ordered, controls):
    def cli(op, data=None, *args):
        p = subprocess.run([th, op, root, *args], input=json.dumps(data) if data else "",
                           text=True, capture_output=True)
        if p.returncode:
            raise ValueError(f"{op} {args} {data}: {p.stderr}")
        return json.loads(p.stdout)

    schema = dict(retain_source=True, fields=[dict(name="meta", kind="Json", fast=True,
                                                  infer_dates=True, expand_dots=True)])
    docs = [dict(id=k, stored="", fields=[dict(name="meta", value=dict(Json=dict(value=json.dumps(row))))])
            for k, row in ROWS.items()]
    for gen in (1, 2):
        result = cli("commit-typed", dict(schema=schema, documents=docs)) if gen == 1 else cli("compact")
        check("generation", result, dict(generation=gen))
        for doc in docs:
            check("stored source", cli("get-typed", None, doc["id"]), doc)
        for text, expected in queries.items():
            page = cli("query-typed", None, text)
            check(text, sorted(h["id"] for h in page["hits"]), expected)
            check(text, page["total"], len(expected))
        for text, slop, expected in controls:
            phrase = dict(keys=["event", "text"], text=text)
            clause = dict(field="meta", kind="json", slop=slop, tantivy_slop=True,
                          tantivy_json_positions=True, json=dict(ScoredPhrase=phrase))
            page = cli("search", dict(clauses=[clause], tantivy_stats=True))
            check((text, slop), sorted(h["id"] for h in page["hits"]), sorted(expected))
            # Both words occur in six rows. JSON length is one; the field has
            # 16 phrase tokens, five dates and three tokens in the plain date.
            idf = len(text.split()) * math.log((len(ROWS) + 1) / 6.5)
            for hit in page["hits"]:
                score, freq = expected[hit["id"]]
                value = hit["score"]
                tf = value * (0.3 + 0.9 * len(ROWS) / 24) / (2.2 * idf - value)
                if not math.isclose(tf, freq, abs_tol=1e-6):
                    raise ValueError((text, slop, hit, tf, freq))
                if not slop and not math.isclose(value, score, rel_tol=2e-5, abs_tol=1e-6):
                    raise ValueError((text, slop, hit, score))
        bounds = dict(keys=PATH["keys"], lower={"Date": {"value": -1000}}, upper={"Date": {"value": 3000}},
                      include_lower=True, include_upper=True)
        query = dict(clauses=[dict(field="meta", kind="json", json=dict(FastRange=bounds))])
        key = dict(field="", kind="json", json=PATH, ascending=True)
        page = cli("search-sorted", dict(query=query, keys=[key]))
        check("sort", [h["id"] for h in page["hits"]], ordered)
        specs = [dict(name=k, level=dict(kind=k, json=PATH)) for k in ("terms", "stats")]
        specs.append(dict(name="time", level=dict(kind="date_histogram", interval=1000, json=PATH)))
        buckets = cli("aggregate-tree", dict(query=query, tree=dict(specs=specs)))
        check("terms", {b["path"][1]: b["count"] for b in buckets if b["path"][0] == "terms"}, terms)
        check("histogram", {b["path"][1]: b["count"] for b in buckets if b["path"][0] == "time"}, histogram)
        row, = [b for b in buckets if b["path"][0] == "stats"]
        check("stats", {k: row[k] for k in stats}, stats)
        print(f"Generation {gen}: {len(queries)} JSON queries, source, fast range, "
              f"sort, terms, stats, histogram, {len(controls)} phrase controls")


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
        results = json.loads(subprocess.check_output(worker))
        with tempfile.TemporaryDirectory() as root:
            compare(args.th, root, *results)
