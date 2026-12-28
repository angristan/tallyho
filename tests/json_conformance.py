"""Optional synthetic differential test. See docs/testing/json-conformance.md."""

import argparse
import json
import subprocess
import sys
import tempfile


SCHEMA = dict(retain_source=True, fields=[
    dict(name="meta", kind="Json"),
    dict(name="raw", kind="Json", analyzer=dict(tokenizer=dict(kind="raw", lowercase=False))),
    dict(name="title", kind="Text"),
    dict(name="team", kind="Keyword"),
])

# Tantivy syntax -> th query-typed expression.
CASES = {
    "meta.ok:true": 'meta:["ok"]@bool:true',
    "meta.ok:false": 'meta:["ok"]@bool:false',
    "meta.delta:-3": 'meta:["delta"]@i64:-3',
    "meta.x:1.5": 'meta:["x"]@f64:1.5',
    "meta.x:[1 TO 10]": 'meta:["x"]@number:[1 TO 10]',
    "meta.x:{1 TO 2}": 'meta:["x"]@number:{1 TO 2}',
    "meta.delta:[-4 TO 0]": 'meta:["delta"]@number:[-4 TO 0]',
    "meta.items.n:[1 TO 7]": 'meta:["items","n"]@number:[1 TO 7]',
    "meta.items.n:7": 'meta:["items","n"]@u64:7',
    "meta.items.n:[2 TO 7]": 'meta:["items","n"]@i64:[2 TO 7]',
    "meta.items.name:red": 'meta:["items","name"]@text:"red"',
    'meta.items.name:"red fox"': 'meta:["items","name"]@text:"red fox"',
    r"meta.items\.name:red": 'meta:["items.name"]@text:"red"',
    'raw.code:"Blue Sky"': 'raw:["code"]@exact:"Blue Sky"',
    'raw.day:"2024-02-29"': 'raw:["day"]@exact:"2024-02-29"',
    "title:guide AND meta.ok:true": 'title:guide AND meta:["ok"]@bool:true',
    "team:east AND meta.items.name:red": 'team:east AND meta:["items","name"]@text:"red"',
    "(meta.delta:-3 OR meta.items.n:7) AND meta.ok:false":
        '(meta:["delta"]@i64:-3 OR meta:["items","n"]@u64:7) AND meta:["ok"]@bool:false',
}


def batches():
    yield dict(
        joined=dict(title="Field Guide", team="east", raw=dict(code="Blue Sky", day="2024-02-29"),
                    meta=dict(ok=True, delta=-3, items=[dict(name="Red Fox", n=1), dict(n=7)])),
        split=dict(title="Guide", team="west", raw=dict(code="blue sky", day="2024-03-01"),
                   meta=dict(ok=False, delta=-3, items=[dict(name=["red", "fox"], n=[1, 9])])),
        dotted=dict(team="east", meta={"items.name": "red", "items": {"name": "blue"}, "x": None}),
        fraction=dict(meta=dict(x=1.5)),
        empty=dict(meta=dict(x=[])),
        gone=dict(title="Guide", team="east", meta=dict(ok=True, items=[dict(name="red fox", n=7)])),
        missing={},
    ), []
    yield dict(joined=dict(title="Guide", meta=dict(ok=False)),
               new=dict(team="east", raw=dict(code="Blue Sky", day="2024-02-29"),
                        meta=dict(ok=False, items=[dict(name="Red Fox", n=[2, 7, 7])]))), ["gone"]
    yield None  # Compact.


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def reference(tv):
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    builder.add_text_field("title")
    builder.add_text_field("team", tokenizer_name="raw")
    builder.add_json_field("meta", fast=True)
    builder.add_json_field("raw", tokenizer_name="raw")
    schema = builder.build()
    live = {}
    for gen, batch in enumerate(batches(), 1):
        if gen == 1 or batch is None:
            index = tv.Index(schema)
            writer = index.writer(num_threads=1)
        updates, deletes = batch or (live, [])
        if gen == 2:
            for key in [*updates, *deletes]:
                writer.delete_documents_by_term("id", key)
        for key in deletes:
            del live[key]
        live.update(updates)
        for key, row in updates.items():
            doc = tv.Document(id=key)
            for field, value in row.items():
                if field in ("meta", "raw"):
                    doc.add_json(field, json.dumps(value))
                else:
                    doc.add_text(field, value)
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()

        def hits(text):
            page = searcher.search(index.parse_query(text), limit=100)
            ids = sorted(searcher.doc(addr).get_first("id") for _, addr in page.hits)
            check((gen, text), len(set(ids)), page.count)
            return ids

        check("Tantivy live", hits("*"), sorted(live))
        check("Tantivy integer bounds", hits("meta.x:[1 TO 10]"), ["fraction"])
        try:
            hits("meta.x:*")
        except ValueError as exc:
            check("Tantivy existence", str(exc),
                  "Unsupported query: Range query need to target a specific field.")
        else:
            raise ValueError("Tantivy accepted meta.x:*")
        yield {th: hits(query) for query, th in CASES.items()}
        if gen >= 2:
            writer.wait_merging_threads()


def document(key, row):
    fields = []
    for field in SCHEMA["fields"]:
        name, kind = field["name"], field["kind"]
        if name in row:
            value = json.dumps(row[name]) if kind == "Json" else row[name]
            fields.append(dict(name=name, value={kind: dict(value=value)}))
    return dict(id=key, stored="", fields=fields)


def run(th, root, snapshots):
    def cli(op, data=None, *args):
        proc = subprocess.run([th, op, root, *args], input=json.dumps(data) if data else "",
                              text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{gen} {op} {args} {data}: {proc.stderr}")
        return json.loads(proc.stdout)

    live = {}
    for gen, (batch, results) in enumerate(zip(batches(), snapshots, strict=True), 1):
        if batch:
            updates, deletes = batch
            for key in deletes:
                del live[key]
            live.update(updates)
            docs = [document(k, row) for k, row in updates.items()]
            result = cli("commit-typed", dict(schema=SCHEMA, documents=docs, deletes=deletes))
        else:
            result = cli("compact")
        check("generation", result, dict(generation=gen))

        def compare(text, expected):
            page = cli("query-typed", None, text)
            check((gen, text, "generation"), page["generation"], gen)
            check((gen, text, "total"), page["total"], len(expected))
            check((gen, text), sorted(h["id"] for h in page["hits"]), expected)

        compare("*", sorted(live))
        for text, expected in results.items():
            compare(text, expected)
        compare('meta:["x"]@i64:[1 TO 10]', [])
        compare('meta:["x"]@f64:[1 TO 10]', ["fraction"])
        compare('meta:["x"]@exists', ["dotted", "empty", "fraction"])
        print(f"generation {gen}: {len(live)} documents, {len(results)} shared queries, 2 differences")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        if not tantivy.__version__.startswith("tantivy v0.26.2,"):
            raise ValueError(tantivy.__version__)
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
