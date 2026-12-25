"""Compare synthetic th import-json documents with Tantivy 0.26.2 IndexWriter.add_json."""

import argparse
from datetime import UTC, datetime, timedelta
import json
import subprocess
import sys
import tempfile


FIELDS = dict(s=("I64", "integer"), u=("U64", "unsigned"), f=("F64", "float"),
              day=("Date", "date"), body=("Text", "text"), tag=("Keyword", "text"),
              meta=("Json", "json"), flag=("Bool", "boolean"))
SCHEMA = dict(retain_source=True, fields=[dict(name=k, kind=kind, multiple=True)
                                          for k, (kind, _) in FIELDS.items()])
ROWS = {
    "single": dict(flag=False, tag="Blue Sky", body='Café "bleu"\nline two',
                   meta={"nested": {"items": [3, 1], "active": True}},
                   day="2020-02-01T04:30:00.123+01:00", s=-7, u=0, f=1.25),
    "many": dict(s=[3, -2, 3], u=[9, 0, 9], f=[-2.5, 1, -2.5],
                 day=["1970-01-01T00:00:02Z", "1969-12-31T23:59:59Z"],
                 body=["two words", "one"], tag=["Blue", "blue", "Blue"],
                 meta=[{"n": 2}, {"n": 1}], flag=[True, False, True]),
    "partial": dict(body="only text"),
    "empty": dict(tag=[], s=[], meta=[]),
    "missing": {},
}


def check(label, actual, expected):
    # Python equality treats True and 1 as equal.
    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    for name, (kind, method) in FIELDS.items():
        options = dict(tokenizer_name="raw") if kind == "Keyword" else {}
        getattr(builder, f"add_{method}_field")(name, stored=True, **options)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for key, row in ROWS.items():
        writer.add_json(json.dumps(dict(id=key, **row)))
    writer.commit()
    index.reload()
    searcher = index.searcher()
    result = searcher.search(tv.Query.all_query(), limit=len(ROWS))
    check("Tantivy count", result.count, len(ROWS))
    docs = {}
    for _, addr in result.hits:
        row = searcher.doc(addr).to_dict()
        key, = row.pop("id")
        if "day" in row:
            epoch = datetime(1970, 1, 1, tzinfo=UTC)
            row["day"] = [(v - epoch) // timedelta(milliseconds=1) for v in row["day"]]
        docs[key] = row
    writer.wait_merging_threads()
    check("Tantivy IDs", sorted(docs), sorted(ROWS))
    return docs


def run(th, root, docs):
    def cli(op, *args, data=None):
        cmd = [th, op, root, *args]
        proc = subprocess.run(cmd, input=json.dumps(data) if data else "", text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{cmd}: {proc.stderr}")
        return json.loads(proc.stdout)

    documents = [dict(id=k, source=json.dumps(row)) for k, row in ROWS.items()]
    check("import-json", cli("import-json", data=dict(schema=SCHEMA, documents=documents)),
          dict(generation=1))
    for key, expected in docs.items():
        doc = cli("get-typed", key)
        fields = doc.pop("fields")
        check(key, doc, dict(id=key, stored=""))
        # Tantivy groups by name. Preserve the order and multiplicity within each field.
        actual = {}
        for field in fields:
            name = field["name"]
            kind = FIELDS[name][0]
            value = field["value"][kind]["value"]
            if kind == "Json":
                value = json.loads(value)
            if kind == "F64" and type(value) is int:
                value = float(value)
            actual.setdefault(name, []).append(value)
        check(key, actual, expected)
    print(f"import-json: {len(docs)} documents, {len(FIELDS)} field kinds")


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
