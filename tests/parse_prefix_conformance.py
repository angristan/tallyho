"""Compare quoted prefix parsing with the local Tantivy 0.26.2 binding."""

import argparse
import json
import subprocess
import sys
import tempfile


FIELDS = ["title", "body", "literal"]
SCHEMA = dict(fields=[
    dict(name="title", kind="Text"),
    dict(name="body", kind="Text", analyzer=dict(tokenizer=dict(stopwords=["the"]))),
    dict(name="literal", kind="Text", analyzer=dict(tokenizer=dict(kind="raw", lowercase=False))),
])
ROWS = dict(pair="a bee", single="bear", gap="a swift bee", stop="the bear", other="fox")
CASES = [
    ('"be"*', FIELDS),
    ('"!!!"*', FIELDS),
    ('body:""*', FIELDS),
    ('literal:"a be"*', FIELDS),
    ('body:"the"*', FIELDS),
    ('body:"the be"*', FIELDS),
    ('"the be"*', FIELDS),
    ('"the be"*', ["body", "title"]),
    ('"a be"*', FIELDS),
    ('body:"a the be"*', FIELDS),
    ('title:fox OR body:"be"*', FIELDS),
]


def reference(path):
    sys.path.insert(0, path)
    import tantivy as tv

    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    for field, tokenizer in zip(FIELDS, ["default", "filtered", "raw"], strict=True):
        builder.add_text_field(field, tokenizer_name=tokenizer)
    index = tv.Index(builder.build())
    analyzer = (tv.TextAnalyzerBuilder(tv.Tokenizer.simple()).filter(tv.Filter.lowercase())
                .filter(tv.Filter.custom_stopword(["the"])).build())
    index.register_tokenizer("filtered", analyzer)
    writer = index.writer(num_threads=1)
    for key, value in ROWS.items():
        writer.add_document(tv.Document(id=key, **dict.fromkeys(FIELDS, value)))
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()
    for text, fields in CASES:
        query, errors = index.parse_query_lenient(text, fields)
        if any("does not produce at least two terms" not in str(e) for e in errors):
            raise ValueError((text, errors))
        try:
            strict = index.parse_query(text, fields)
        except ValueError as exc:
            if not errors or "does not produce at least two terms" not in str(exc):
                raise
        else:
            if errors or repr(strict) != repr(query):
                raise ValueError((text, strict, query, errors))
        hits = searcher.search(query, limit=len(ROWS)).hits
        yield len(errors), sorted(searcher.doc(addr).get_first("id") for _, addr in hits)


def compare(th, root, results):
    def cli(command, data, reject=False):
        proc = subprocess.run([th, command, root], input=json.dumps(data), text=True,
                              capture_output=True, timeout=10)
        if reject:
            if (proc.returncode, proc.stdout, proc.stderr) != (
                    1, "", "th: invalid arguments, document or query\n"):
                raise ValueError((command, data, proc))
            return None
        proc.check_returncode()
        return json.loads(proc.stdout)

    docs = [dict(id=key, fields=[dict(name=f, value=dict(Text=dict(value=value))) for f in FIELDS])
            for key, value in ROWS.items()]
    cli("commit-typed", dict(schema=SCHEMA, documents=docs))
    for (text, fields), (warnings, expected) in zip(CASES, results, strict=True):
        options = dict(tantivy_phrase_prefix=True)
        if fields != FIELDS:
            options["default_fields"] = fields
        request = dict(text=text, options=options)
        strict = cli("parse-index", request, bool(warnings))
        recovered = cli("parse-index-lenient", request)
        if len(recovered["warnings"]) != warnings or (not warnings and recovered["query"] != strict):
            raise ValueError((request, warnings, recovered))
        page = cli("search", recovered["query"])
        if page["total"] != len(expected) or sorted(h["id"] for h in page["hits"]) != expected:
            raise ValueError((request, expected, page))
    print(f"{len(results)} strict and lenient quoted prefix cases")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        print(json.dumps(list(reference(sys.argv[2]))))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("th")
        parser.add_argument("--binding", required=True)
        args = parser.parse_args()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
        with tempfile.TemporaryDirectory() as root:
            compare(args.th, root, json.loads(subprocess.check_output(worker)))
