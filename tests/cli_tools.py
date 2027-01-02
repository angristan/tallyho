"""Exercise stdin, stdout and exit status: python3 -ISB tests/cli_tools.py ./th."""

import json
import os
import select
import subprocess
import sys
from tempfile import TemporaryDirectory


def invoke(*args, data=None, reject=False):
    raw = data if isinstance(data, str) else json.dumps(data)
    result = subprocess.run([sys.argv[1], *args], input=raw, text=True,
                            capture_output=True, timeout=10)
    if reject:
        assert result.returncode == 1 and not result.stdout and result.stderr.startswith("th:"), result
    else:
        assert result.returncode == 0 and not result.stderr, result
    return result.stdout


def value(*args, **request):
    return json.loads(invoke(*args, data=request))


def stream(*args, **request):
    return [json.loads(row) for row in invoke(*args, data=request).splitlines()]


def check_stdio():
    cmd = [sys.argv[1], "encode-facet"]
    for data in (b"\xff", b'["a"'):
        result = subprocess.run(cmd, input=data, capture_output=True, timeout=10)
        assert result.returncode == 1 and not result.stdout, result
        assert result.stderr == b"th: invalid arguments, document or query\n", result

    if hasattr(select, "epoll"):
        # A real EINVAL from read(2) must remain an I/O failure.
        with select.epoll() as fd:
            result = subprocess.run(cmd, stdin=fd, capture_output=True, timeout=10)
        assert result.returncode == 1 and not result.stdout, result
        assert result.stderr == b"th: I/O failure\n", result

    # Close the reader before starting th so even a short write fails.
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as out:
        result = subprocess.run(cmd, input=b'["a"]', stdout=out, stderr=subprocess.PIPE, timeout=10)
        assert result.returncode == 1 and result.stderr == b"th: I/O failure\n", result
        result = subprocess.run([sys.argv[1], "--help"], stdout=out, stderr=subprocess.STDOUT, timeout=10)
        assert result.returncode == 1, result


def check_text():
    help_text = invoke("--help")
    for op in ("search-after", "search-sorted-after", "search-highlighted", "commit-typed", "get-typed", "schema", "analyzer",
               "typed-aggregate", "tokenize", "with-stopwords", "analyze-tokens", "parse", "parse-lenient",
               "commit-with-payload", "commit-typed-with-payload", "import-json-with-payload", "append INDEX",
               "query-typed", "parse-typed", "train-model", "encode-text", "model-info",
               "commit-text", "search-text", "commit-vectors", "knn", "hybrid", "question-clauses", "search-notes",
               "build-ann", "sync-ann", "ann-knn", "ann-hybrid", "suggest", "typo-search", "spelling-search",
               "split-passages", "plan-passages", "commit-passages", "search-passages", "ann-passages",
               "fast-values", "fast-field-values", "terms-with-prefix", "fast-stats",
               "top-hits", "search-sorted", "numeric-buckets",
               "fast-json", "fast-json-stats", "visit-fast-json", "typed-fast-range", "import-json",
               "split-compounds", "shingles", "filter-buckets", "missing-bucket", "multi-terms",
               "multi-collect", "collect-facets", "facet-filter", "encode-facet", "decode-facet",
               "best-passage", "parse-typed-lenient", "maintain-report INDEX", "gc-staging INDEX",
               "similar-text", "aggregate-tree", "parse-index", "parse-index-lenient", "query-index", "gc INDEX"):
        assert op in help_text
    search_text, = (line for line in help_text.splitlines() if line.strip().startswith("search-text "))
    for option in ("fusion?", "evidence?", "answer?"):
        assert option in search_text
    for parts, path in [([], "/"), (["a/b", "%", "%2F", "海\\島"], "/a%2Fb/%25/%252F/海\\島")]:
        assert json.loads(invoke("encode-facet", data=parts)) == path
        assert json.loads(invoke("decode-facet", data=json.dumps(path))) == parts
    for path in ["/%2f", "/%2", "/%海", "/%2é", "/a//b", "/a\x00b"]:
        invoke("decode-facet", data=json.dumps(path), reject=True)
    invoke("encode-facet", data=["a", ""], reject=True)
    tokens = value("tokenize", text="Red fox")
    assert tokens == value("analyze-tokens", text="Red fox")
    assert tokens[1] == dict(text="fox", start=4, end=7, position=1, position_length=1)
    raw = value("tokenize", text="Red fox", tokenizer=dict(kind="raw", lowercase=False))
    assert [t["text"] for t in raw] == ["Red fox"]
    config = value("with-stopwords", preset="de", tokenizer=dict(language="de_snowball", stopwords=["Rot"]))
    assert len(config["stopwords"]) == 232 and "rot" in config["stopwords"]
    assert value("tokenize", text="Rot und Häuser", tokenizer=config) == [
        dict(text="haus", start=8, end=15, position=2, position_length=1)]
    invoke("with-stopwords", data=dict(preset="es", tokenizer=dict(language="de_snowball")), reject=True)
    invoke("with-stopwords", data=dict(preset="unknown"), reject=True)
    analyzer = dict(synonyms=[dict(name="fox", value="vixen")])
    assert value("analyze_tokens", text="Red fox", analyzer=analyzer)[1]["text"] == "vixen"
    assert value("parse", text="body:red")["clauses"][0]["field"] == "body"
    invoke("parse", data=dict(text="red-fox"), reject=True)
    assert value("parse", text="red-fox", options={})["clauses"][0]["kind"] == "phrase"
    options = dict(default_fields=["title"])
    query = value("parse", text="fox", options=options)
    assert query["clauses"][0]["field"] == "title"
    assert value("parse-lenient", text="fox", options=options) == dict(query=query, warnings=[])
    recovered = value("parse-lenient", text="fox bad~3")
    assert recovered["warnings"][0]["offset"] == 4
    assert [c["text"] for c in recovered["query"]["clauses"]] == ["fox"]
    invoke("parse", "index", data=dict(text="fox"), reject=True)
    invoke("parse-lenient", data=dict(text="fox", options=dict(default_fields=["", ""])), reject=True)
    invoke("tokenize", data=dict(text="fox", tokenizer=dict(kind="unknown")), reject=True)
    invoke("analyze-tokens", data=dict(text="fox", analyzer=dict(language="unknown")), reject=True)


def check_filters():
    request = dict(text="Raincoat sale", dictionary=["rain", "coat"])
    parts = value("split-compounds", **request)
    assert [t["text"] for t in parts] == ["rain", "coat", "sale"]
    pairs = value("shingles", tokens=parts, width=2)
    analyzer = dict(compounds=request["dictionary"], shingle_width=2)
    assert value("analyze-tokens", text=request["text"], analyzer=analyzer) == pairs
    invoke("analyze-tokens", data=dict(text="x", analyzer=dict(shingle_width=1)), reject=True)
    assert pairs == [dict(text="rain coat", start=0, end=8, position=0, position_length=2),
                     dict(text="coat sale", start=4, end=13, position=1, position_length=2)]
    assert value("shingles", tokens=parts, width=3, preserve_original=True)[0] == parts[0]
    tokens = value("tokenize", text=request["text"])
    kept = value("split_compounds", **request, tokens=tokens, preserve_original=True)
    assert kept == [dict(tokens[0], position_length=2), *parts]
    invoke("shingles", data=dict(tokens=kept, width=2), reject=True)
    invoke("shingles", data=dict(tokens=parts, width=5), reject=True)
    invoke("split-compounds", data=dict(request, text="wrong", tokens=tokens), reject=True)
    invoke("split-compounds", data=dict(request, dictionary=[]), reject=True)


def check_field_preview(index):
    text = "Red the Fox"
    raw = dict(tokenizer=dict(kind="raw", lowercase=False))
    schema = dict(fields=[dict(name="title", kind="Text"), dict(name="code", kind="Text", analyzer=raw)])
    value("import-json", index, schema=schema, analyzer=dict(tokenizer=dict(stopwords=["the"])),
          documents=[dict(id="a", source=json.dumps(dict(title=text, code=text)))])
    default = value("analyzer", index)
    expected = {"title": ["red", "fox"], "code": [text]}
    for field in value("schema", index)["fields"]:
        tokens = value("analyze-tokens", text=text, analyzer=field.get("analyzer", default))
        words = [token["text"] for token in tokens]
        assert words == expected[field["name"]]
        assert sorted(words) == [row["term"] for row in value("terms", index, field=field["name"])]


def check_index_parse(index):
    schema = dict(fields=[dict(name="body", kind="Text")])
    docs = [dict(id=key, fields=[dict(name="body", value=dict(Text=dict(value=body)))])
            for key, body in [("a", "red fox"), ("b", "blue fox")]]
    value("commit-typed", index, schema=schema,
          analyzer=dict(tokenizer=dict(stopwords=["the"])), documents=docs)
    text = "+body:the body:red"
    query = value("parse-index", index, text=text)
    assert [c["text"] for c in query["clauses"]] == ["red"]
    page = value("query-index", index, text)
    assert page == value("search", index, **query) and page["total"] == 1
    assert value("query-index", index, "the -body:red")["total"] == 0
    result = value("parse-index-lenient", index, text="the wrong:x red",
                   options=dict(default_fields=["body"]))
    assert [w["offset"] for w in result["warnings"]] == [4]
    assert value("search", index, **result["query"]) == page
    invoke("parse-index", index, data=dict(text="wrong:x"), reject=True)
    invoke("query-typed", index, text, reject=True)


def check_typed(index):
    schema = dict(fields=[dict(name="price", kind="U64")])
    analyzer = dict(language="en")
    document = dict(id="a", fields=[dict(name="price", value={"U64": dict(value=950)})], stored="sku")
    batch = dict(schema=schema, analyzer=analyzer, documents=[document])
    assert value("commit-typed", index, **batch) == dict(generation=1)
    assert value("get_typed", index, "a") == document
    assert value("schema", index)["fields"][0]["kind"] == "U64"
    assert value("analyzer", index)["language"] == "en"
    query = value("parse-typed", schema=schema, text="price:[950 TO 1000}")
    assert value("query-typed", index, "price:[950 TO 1000}") == value("search", index, **query)
    assert value("query-typed", index, "price:950")["hits"][0]["id"] == "a"
    recovered = value("parse-typed-lenient", schema=schema, text="price:950 price:-1")
    assert [w["offset"] for w in recovered["warnings"]] == [10]
    assert value("search", index, **recovered["query"])["total"] == 1
    skipped = value("parse-typed-lenient", schema=schema, text="price:-1")
    assert value("count", index, **skipped["query"])["total"] == 0
    assert value("fast-values", index, field="price", id="a") == [document["fields"][0]["value"]]
    assert value("fast-field-values", index, field="price", ids=["a", "a"]) == [document["fields"][0]["value"]] * 2
    invoke("fast-field-values", index, data=dict(field="price", ids=["a", "unknown"]), reject=True)
    assert value("fast-stats", index, field="price")["max"] == document["fields"][0]["value"]
    invoke("missing-bucket", index, data=dict(field="unknown"), reject=True)
    invoke("parse-typed", data=dict(schema=schema, text="price:-1"), reject=True)
    invoke("query-typed", index, "other:1", reject=True)
    aggregation = dict(levels=[dict(kind="stats", field="price")])
    row, = value("typed-aggregate", index, aggregation=aggregation)
    assert row["min_u64"] == row["max_u64"] == row["sum"] == 950
    counts = value("multi-collect", index, query=dict(limit=0),
                   aggregations=[dict(name="prices", aggregation=aggregation)])
    assert counts["aggregations"] == [dict(name="prices", buckets=[row])]
    assert counts["page"] == dict(total=1, generation=1, hits=[])
    invoke("facet-filter", index, data=dict(field="price", path="/"), reject=True)
    invoke("typed-aggregate", index, data=dict(aggregation=dict(levels=[
        dict(kind="stats", field="price", numeric_type="i64")])), reject=True)
    invoke("commit", index, data=dict(analyzer=analyzer, deletes=["a"]), reject=True)
    invoke("get-typed", index, reject=True)
    invoke("schema", index, "extra", reject=True)
    assert value("commit-typed-with-payload", index, batch=batch, payload="p2") == dict(generation=2)
    wrong = dict(batch, schema=dict(fields=[dict(name="price", kind="I64")]), documents=[], deletes=["a"])
    invoke("commit-typed-with-payload", index, data=dict(batch=wrong, payload="bad"), reject=True)
    assert value("payload", index) == "p2"
    assert value("get-typed", index, "a") == document
    assert value("commit-typed", index, schema=schema, analyzer=analyzer, deletes=["a"]) == dict(generation=3)
    assert value("payload", index) == "p2"
    invoke("get-typed", index, "a", reject=True)


def check_import_json(index):
    schema = dict(fields=[dict(name="title", kind="Text", required=True),
                          dict(name="score", kind="I64", indexed=False, fast=True, multiple=True),
                          dict(name="address", kind="Ip", indexed=False, fast=True),
                          dict(name="j", kind="Json", stored=False, fast=True, indexed=False)])
    docs = [dict(id="a", source='{"title":"Map","score":[1,9],"address":"::1","j":{"a.b":false}}'),
            dict(id="b", source='{"title":"Guide","score":5,"score":5,"j":{"a":{"b":"private"}}}')]
    assert value("import-json", index, schema=schema, documents=docs) == dict(generation=1)
    assert [f["name"] for f in value("get-typed", index, "b")["fields"]] == ["title"]
    assert "private" not in invoke("get", index, "b")
    for source in ('{"title":55}', '{"title":"late","score":[[7]]}', '{"title":"x","missing":null}', '{}'):
        late = [dict(id="b", source='{"title":"Changed"}'), dict(id="c", source=source)]
        invoke("import-json", index, data=dict(schema=schema, documents=late, deletes=["a"]), reject=True)
    assert value("stats", index)["generation"] == 1
    assert value("query-index", index, "guide")["total"] == 1
    opts = dict(extended_operators=True)
    for field, literal, args, expected in [
            ("score", "{1 TO 9}", dict(lower={"I64": dict(value=1)}, upper={"I64": dict(value=9)},
                                      include_lower=False, include_upper=False), "b"),
            ("address", "<=::1", dict(upper={"Ip": dict(value="::1")}), "a")]:
        bound = value("typed-fast-range", schema=schema, field=field, **args)
        query = value("parse-index", index, text=f"{field}:FAST_RANGE({literal})", options=opts)
        assert query["clauses"] == [bound]
        assert [h["id"] for h in value("search", index, **query)["hits"]] == [expected]
        invoke("typed-range", data=dict(schema=schema, field=field, **args), reject=True)
    for args, ids in [('["a.b"]', ["a"]), ('["a"]', []), ('["a"], true', ["b"]), ('[], true', ["a", "b"])]:
        query = value("parse-index", index, text=f"j:FAST_EXISTS({args})", options=opts)
        assert [h["id"] for h in value("search", index, **query)["hits"]] == ids
    replacement = dict(schema=schema, documents=docs[1:])
    assert value("import-json-with-payload", index, batch=replacement, payload="feed:9") == dict(generation=2)
    invoke("import-json-with-payload", index, data=dict(batch=dict(schema=schema, documents=late,
           deletes=["a"]), payload="feed:10"), reject=True)
    assert value("payload", index) == "feed:9"
    assert value("query-index", index, "map")["total"] == 1
    assert value("import-json", index, schema=schema, deletes=["a"]) == dict(generation=3)
    assert value("payload", index) == "feed:9"
    assert value("import-json-with-payload", index, batch=replacement, payload="") == dict(generation=4)
    assert value("payload", index) == ""
    assert value("verify", index)["documents"] == 1


def check_fast_json(index):
    schema = dict(fields=[dict(name="meta", kind="Json", fast=True, stored=False)])
    def doc(id_, **obj):
        return dict(id=id_, fields=[dict(name="meta", value={"Json": dict(value=json.dumps(obj))})])
    docs = [doc('a"\n', x=[7, None, 7], title="red red red"),
            doc("b", x=[8, "7"], title="red red"), doc("c", x={}), doc("d")]
    assert value("commit-typed", index, schema=schema, documents=docs) == dict(generation=1)
    selector = dict(field="meta", keys=["x"], kind="U64")
    seven = {"U64": dict(value=7)}
    row = value("fast-json", index, id=docs[0]["id"], **selector)
    assert row == dict(present=True, has_null=True, values=[seven, seven])
    summary = value("fast-json-stats", index, **selector)
    assert summary == dict(present=3, has_null=1, values=dict(documents=4, missing=2, count=3,
                           cardinality=2, max_per_document=2, min=seven, max={"U64": dict(value=8)}))
    rows = stream("visit-fast-json", index, selector=selector)
    assert [r["id"] for r in rows] == [d["id"] for d in docs]
    for r in rows:
        assert r["projection"] == value("fast-json", index, id=r["id"], **selector)
    q = value("parse-index", index, text='meta:["title"]@scored_phrase:"red red"')
    assert stream("visit_fast_json", index, selector=selector, query=dict(q, limit=0)) == rows[:2]
    assert stream("visit-fast-json", index, selector=selector, query=dict(allowed_ids=[])) == []
    assert value("search", index, **q)["hits"][0]["id"] == docs[0]["id"]
    keys = [dict(kind="json", field="", json=selector)]
    assert [h["id"] for h in value("search-sorted", index, keys=keys, query=q)["hits"]] == ["b", docs[0]["id"]]
    full = value("search-sorted", index, keys=keys, query=q)
    assert stream("search-sorted-after", index, keys=keys, query=dict(q, limit=1)) == [
        dict(full, hits=[hit]) for hit in full["hits"]]
    bad = dict(selector, kind="Keyword")
    invoke("fast-json-stats", index, data=bad, reject=True)
    invoke("visit-fast-json", index, data=dict(selector=bad, query=dict(allowed_ids=[])), reject=True)
    invoke("search-sorted", index, data=dict(keys=[dict(keys[0], json=dict(selector, keys=[]))]), reject=True)


def check_multiple(index):
    schema = dict(fields=[dict(name="reading", kind="F64", multiple=True)])
    def doc(id_, *xs):
        return dict(id=id_, fields=[dict(name="reading", value={"F64": {"value": x}}) for x in xs])
    docs = [doc("a", 0.125, -0.75, 0.125), doc("b", 0.25, 1.0), doc("c")]
    value("commit-typed", index, schema=schema, documents=docs)
    buckets = dict(field="reading", interval=0.5)
    def bins(**kwargs):
        return [(b["key"]["F64"]["value"], b["count"])
                for b in value("numeric-buckets", index, **kwargs)]
    assert bins(buckets=buckets) == [(-1.0, 1), (0.0, 2), (1.0, 1)]
    assert bins(buckets=dict(buckets, min_doc_count=0, extended_bounds=dict(min=-1.5, max=2.0),
                             hard_bounds=dict(min=-0.5, max=1.5))) == [
        (-0.5, 0), (0.0, 2), (0.5, 0), (1.0, 1), (1.5, 0)]
    assert bins(buckets=dict(field="reading"), query=dict(allowed_ids=["a"], limit=0)) == [
        (-0.75, 1), (0.125, 1)]
    assert value("query-typed", index, "reading:{-0.75 TO 0.125}")["total"] == 0
    assert value("fast-stats", index, field="reading")["count"] == 5
    assert value("fast-values", index, field="reading", id="a") == [f["value"] for f in docs[0]["fields"]]
    invoke("numeric-buckets", index, data=dict(buckets=dict(buckets, interval=0.0)), reject=True)
    invoke("numeric-buckets", index, data=dict(buckets=dict(buckets, max_buckets=2)), reject=True)
    value("compact", index)
    assert bins(buckets=buckets, query=dict(allowed_ids=["a"])) == [(-1.0, 1), (0.0, 1)]


def check_buckets(index):
    def teams(**options):
        level = dict(kind="terms", field="team", **options)
        rows = value("aggregate", index, aggregation=dict(levels=[level]))
        return [(row["path"], row["count"]) for row in rows]

    assert teams(missing="other", order="count_asc") == [(["other"], 1), (["alpha"], 2)]
    assert teams(missing="absent", order="key_asc") == [(["absent"], 1), (["alpha"], 2)]
    assert teams(missing="other", order="key_desc") == [(["other"], 1), (["alpha"], 2)]
    assert teams(missing="other", order="count_asc", min_doc_count=2, size=1) == [(["alpha"], 2)]
    assert teams(missing="alpha") == [(["alpha"], 3)]
    level = dict(kind="terms", field="team", missing="other", size=1, terms_metadata=True)
    summary, bucket = value("aggregate", index, aggregation=dict(levels=[level]))
    assert (summary["path"], summary["count"]) == ([], 0)
    assert summary["sum_other_doc_count"] == 1 and summary["doc_count_error_upper_bound"] == 0
    assert (bucket["path"], bucket["count"]) == (["alpha"], 2)
    assert "sum_other_doc_count" not in bucket and "doc_count_error_upper_bound" not in bucket
    a = dict(name="first", query=dict(allowed_ids=["a"]))
    base = dict(allowed_ids=["a", "b"], limit=0)
    buckets = dict(filters=[a], other="rest")
    assert value("filter_buckets", index, query=base, buckets=buckets) == [
        dict(name="first", count=1, buckets=[]), dict(name="rest", count=1, buckets=[])]
    assert value("missing-bucket", index, field="team") == dict(name="team", count=1, buckets=[])
    nested = dict(levels=[dict(kind="terms", field="team")])
    missing = value("missing-bucket", index, field="unknown", query=base, nested=nested)
    assert missing["count"] == missing["buckets"][0]["count"] == 2
    fields = ["team", "region"]
    assert value("multi-terms", index, buckets=dict(fields=fields), query=base) == [
        dict(key=[{"Keyword": {"value": "alpha"}}, {"Keyword": {"value": "west"}}], count=2)]
    tree = dict(specs=[
        dict(name="split", level=dict(kind="filters"), **buckets),
        dict(name="pair", parent=0, level=dict(kind="multi_terms"), fields=fields),
        dict(name="only_a", parent=1, level=dict(kind="filter"), filter=a["query"]),
        dict(name="absent", parent=0, level=dict(kind="missing", field="team"))])
    rows = value("aggregate-tree", index, query=base, tree=tree)
    pair = '["alpha","west"]'
    assert [(r["path"], r["count"]) for r in rows] == [
        (["split", part] + path, count) for part in ["first", "rest"] for path, count in [
            ([], 1), (["pair", pair], 1), (["pair", pair, "only_a", "match"], int(part == "first")),
            (["absent", "team"], 0)]]
    assert value("multi-collect", index, query=base, tree=tree)["tree"] == rows
    invoke("aggregate-tree", index, data=dict(query=base, tree=dict(tree, max_buckets=7)), reject=True)
    invoke("filter-buckets", index, data=dict(buckets=dict(buckets, other="first")), reject=True)
    invoke("multi-terms", index, data=dict(buckets=dict(fields=["team", "team"])), reject=True)
    invoke("multi-terms", index, data=dict(buckets=dict(fields=fields, max_work=1)), reject=True)
    invoke("missing-bucket", data=dict(field="team"), reject=True)


def check_tree(index):
    value("commit", index, documents=[
        dict(id=key, tags=[dict(name="topic", value="rust")], numbers=[dict(name="n", value=n)])
        for key, n in [("a", 2), ("b", 6)]])
    specs = [
        dict(name="by_topic", level=dict(kind="terms", field="topic")),
        dict(name="total", parent=0, level=dict(kind="sum", field="n")),
        dict(name="mean", parent=0, level=dict(kind="avg", field="n"))]
    tree = dict(specs=specs)
    rows = value("aggregate-tree", index, tree=tree)
    assert [row["path"] for row in rows] == [
        ["by_topic", "rust"], ["by_topic", "rust", "total", "n"], ["by_topic", "rust", "mean", "n"]]
    assert (rows[0]["count"], rows[1]["sum"], rows[2]["avg"]) == (2, 8, 4)
    rows = value("aggregate-tree", index, tree=tree, query=dict(allowed_ids=["b"], limit=0))
    assert (rows[0]["count"], rows[1]["sum"], rows[2]["avg"]) == (1, 6, 6)
    invoke("aggregate-tree", index, data=dict(tree=dict(tree, max_buckets=2)), reject=True)
    invoke("aggregate-tree", index, data=dict(tree=dict(specs=[specs[1]])), reject=True)
    ranked = dict(name="best", parent=0, level=dict(kind="top_hits", field="n", size=1))
    empty = dict(name="count", parent=0, level=dict(kind="top_hits", field="", size=0))
    request = dict(specs=[specs[0], ranked, empty])
    rows = value("aggregate-tree", index, tree=request, query=dict(limit=0, offset=100))
    assert "hits" not in rows[0]
    assert rows[1]["path"] == ["by_topic", "rust", "best", "hits"]
    assert rows[1]["count"] == 2 and rows[1]["hits"] == [dict(id="b", score=0)]
    assert rows[2]["count"] == 2 and rows[2]["hits"] == []
    combined = value("multi-collect", index, query=dict(limit=0), tree=request)
    assert combined["tree"] == rows and combined["page"]["total"] == 2 and not combined["page"]["hits"]
    ranked["level"]["order"] = "asc"
    assert value("aggregate-tree", index, tree=request)[1]["hits"] == [dict(id="a", score=0)]


def check_collectors(index):
    def book(key, body, *categories):
        return dict(id=key, text=[dict(name="body", value=body)],
                    tags=[dict(name="topic", value=c) for c in categories])
    value("commit", index, documents=[
        book("a", "cat ... car", "/books/art/a", "/books/art/b", "/books"),
        book("b", "cat", "/books/history"), book("c", "cat", "/bookstore")])
    query = value("facet-filter", index, field="topic", path="/books")
    assert value("count", index, **query)["total"] == 2
    groups = value("collect-facets", index, query=dict(query, limit=1),
                   facets=dict(field="topic", roots=["/", "/books"]))
    assert groups == [
        dict(root="/", count=2, children=[dict(path="/books", count=2)]),
        dict(root="/books", count=2, children=[dict(path="/books/art", count=1),
                                              dict(path="/books/history", count=1)])]
    query["limit"] = 1
    agg = dict(levels=[dict(kind="facet", field="topic", prefix="/books")])
    named = dict(name="categories", aggregation=agg)
    combined = value("multi-collect", index, query=query, aggregations=[named])
    assert combined["page"] == value("search", index, **query)
    assert combined["aggregations"] == [
        dict(name="categories", buckets=value("aggregate", index, query=query, aggregation=agg))]
    text = dict(id="a", field="body", width=3, query=dict(clauses=[dict(kind="prefix", text="ca")]))
    best = value("best-passage", index, **text, open="<b>", close="</b>")
    assert best["start"] == 8 and best["end"] == 11 and best["html"] == "<b>car</b>"
    assert best["score"] > 0 and best["spans"] == [dict(start=0, end=3)]
    first = value("snippet", index, **text)
    assert first["text"] == "cat" and first["value_index"] == best["value_index"] == 0
    invoke("multi-collect", index, data=dict(query=query, aggregations=[named, named]), reject=True)
    invoke("collect-facets", index, data=dict(facets=dict(field="topic", roots=["bad"])), reject=True)
    invoke("best-passage", index, data=dict(text, width=0), reject=True)


def check_text_options(index):
    schema = dict(fields=[dict(name="body", kind="Text", index_option="freq", fieldnorms=False),
                          dict(name="hidden", kind="Text", index_option="basic", stored=False)])
    docs = [dict(id=key, source=json.dumps(dict(body=text, hidden=text)))
            for key, text in [("a", "red red"), ("b", "red")]]
    value("import-json", index, schema=schema, documents=docs)
    for field, frequency in [("body", 2), ("hidden", 1)]:
        assert stream("postings", index, field=field, term="red") == [
            dict(id="a", frequency=frequency, positions=[]), dict(id="b", frequency=1, positions=[])]
    term = dict(field="body", text="red")
    a, b = value("search", index, clauses=[term])["hits"]
    assert a["id"] == "a" and a["score"] > b["score"]
    capped = value("search", index, clauses=[dict(term, index_option="basic")])
    assert [h["score"] for h in capped["hits"]] == [b["score"], b["score"]]
    invoke("search", index, data=dict(clauses=[dict(field="body", kind="phrase", text="red red")]), reject=True)
    for query in [dict(limit=0), dict(clauses=[dict(text="absent")])]:
        assert value("search-highlighted", index, query=query, fields=[dict(field="body")])["hits"] == []
        for field in ("hidden", "unknown"):
            invoke("search-highlighted", index, data=dict(query=query, fields=[dict(field=field)]), reject=True)


def check_repeated_text(index):
    schema = dict(fields=[dict(name="body", kind="Text", multiple=True)])
    def doc(key, *values):
        return dict(id=key, fields=[dict(name="body", value={"Text": {"value": s}}) for s in values])

    value("commit-typed", index, schema=schema, documents=[doc("a", "red", "fox", "🐈fox fox")])
    value("commit-typed", index, schema=schema, documents=[doc("b", "red")])
    request = dict(id="a", field="body", width=7, query=dict(clauses=[dict(text="fox")]))

    def highlights():
        first = value("snippet", index, **request)
        best = value("best-passage", index, **request)
        assert (first["value_index"], first["text"]) == (1, "fox")
        assert (best["value_index"], best["text"], best["start"], best["end"]) == (2, "fox fox", 4, 11)

        query = request["query"]
        page = value("search", index, **query)
        for options, passage, snippet in [({}, best, None), (dict(mode="snippet"), None, first)]:
            field = dict(field="body", width=7, **options)
            result = value("search-highlighted", index, query=query, fields=[field])
            highlight = dict(field="body", passage=passage, snippet=snippet)
            assert result == dict(page, hits=[dict(hit=page["hits"][0], highlights=[highlight])])

    highlights()
    value("compact", index)
    highlights()


def check_similar_text(index):
    text = [dict(name="body", value="Red fox red")]
    page = value("similar-text", index, text=text)
    assert page["total"] == 2 and {h["id"] for h in page["hits"]} == {"a", "b"}
    assert [h["id"] for h in value("similar", index, "a")["hits"]] == ["b"]
    compatibility = dict(tantivy_mlt=True, min_df=1)
    indexed = value("similar", index, "a", **compatibility)
    assert indexed == value("similar-text", index, text=text, options=compatibility)
    assert [h["id"] for h in indexed["hits"]] == ["a", "b"]
    seed = [dict(name="body", value="Red fox rose")]
    options = dict(min_df=1, max_word_len=3, exclude_terms=["red"], boost=0)
    hit, = value("similar-text", index, text=seed, options=options)["hits"]
    assert hit["id"] == "a" and hit["score"] == 0
    hit, = value("similar-text", index, text=seed, options=dict(min_df=1, min_word_len=4))["hits"]
    assert hit["id"] == "b" and hit["score"] > 0
    assert value("similar-text", index, text=[])["total"] == 0
    invoke("similar-text", index, data={}, reject=True)
    invoke("similar-text", index, data=dict(text=text, options=dict(boost=-1)), reject=True)


def check(index):
    schema = {"fields": [{"name": "price", "kind": "U64"}]}
    price = {"field": "price", "schema": schema}
    amount = {"U64": {"value": 950}}
    doc = value("typed-document", schema=schema, document={
        "id": "a", "fields": [{"name": "price", "value": amount}]})
    clause = value("typed-clause", **price, value=amount)
    assert doc["numbers"][0]["value"] == clause["low"] == clause["high"] == 950 - 2**63
    assert value("typed-filter", **price, value=amount)["boost"] == 0
    bound = value("typed-range", **price, upper=amount, include_upper=False)
    assert bound["high"] == clause["high"] and not bound["include_upper"]
    doc["text"] = [{"name": "body", "value": "Red fox red"}]
    doc["tags"] = [{"name": "team", "value": "alpha"}, {"name": "region", "value": "west"}]
    other = dict(doc, id="b", text=[{"name": "body", "value": "red rose"}])
    value("commit", index, documents=[doc, other, {"id": "c"}])
    check_buckets(index)
    check_similar_text(index)
    assert value("schema", index) is None
    invoke("query-typed", index, "price:950", reject=True)
    invoke("parse-index", index, data=dict(text="anything"), reject=True)
    prefix = dict(field="body", kind="prefix", text="r")
    assert value("search", index, clauses=[dict(prefix, max_expansions=2)])["total"] == 2
    invoke("search", index, data=dict(clauses=[dict(prefix, max_expansions=1)]), reject=True)
    rx = dict(clauses=[dict(field="body", kind="regex_phrase", terms=["r.d", "fo.*"])])
    assert [r["id"] for r in value("search", index, **rx)["hits"]] == ["a"]
    groups = value("top-hits", index, field="team", per_group=1, query=dict(limit=0))
    assert [(g["key"], g["count"], len(g["hits"])) for g in groups] == [("alpha", 2, 1)]
    assert value("top-hits", index, field="team", prefix="/") == []
    assert value("fast-values", index, field="team", id="a", kind="keyword") == [{"Keyword": {"value": "alpha"}}]
    assert value("fast-stats", index, field="price", kind="number")["missing"] == 1
    keys = [dict(kind="keyword", field="team"), dict(kind="id", field="")]
    assert [h["id"] for h in value("search-sorted", index, keys=keys)["hits"]] == ["b", "a", "c"]
    invoke("fast-values", index, data=dict(field="price", kind="number"), reject=True)
    invoke("fast-values", index, data=dict(field="team", kind="invalid", id="a"), reject=True)
    invoke("fast-stats", index, data=dict(field="price", kind="number", id="a"), reject=True)
    invoke("fast-stats", index, data=dict(field="price"), reject=True)
    full = value("search-sorted", index, keys=keys)
    assert stream("search-sorted-after", index, keys=keys) == [full]
    assert stream("search-sorted-after", index, keys=keys, query=dict(limit=2)) == [
        dict(full, hits=full["hits"][:2]), dict(full, hits=full["hits"][2:])]
    for query in (dict(limit=0), dict(allowed_ids=[])):
        assert stream("search-sorted-after", index, keys=keys, query=query) == [
            value("search-sorted", index, keys=keys, query=query)]
    for request in ({}, dict(keys=[]), dict(keys=keys, query=dict(offset=1)),
                    dict(keys=keys, query=dict(sort="price")), dict(keys=keys * 5)):
        invoke("search-sorted-after", index, data=request, reject=True)
    invoke("search-sorted", index, data=dict(keys=[]), reject=True)
    assert value("payload", index) == ""
    invoke("get-typed", index, "a", reject=True)
    invoke("typed-aggregate", index, data=dict(aggregation=dict(levels=[
        dict(kind="stats", field="price")])), reject=True)
    assert value("count", index, clauses=[clause], offset=1, limit=1) == {"total": 2}
    assert value("count", index, clauses=[bound]) == {"total": 0}
    assert value("field-stats", index, field="body") == dict(field="body", documents=2, tokens=5)
    red = dict(field="body", term="red")
    stats = value("term-stats", index, **red)
    assert stats == dict(term="red", documents=2, occurrences=3)
    assert value("terms", index, field="body", prefix="r", limit=1) == [stats]
    assert value("terms", index, field="body", prefix="r", after="red")[0]["term"] == "rose"
    assert value("terms-with-prefix", index, field="body", limit=1) == [stats]
    assert value("terms_with_prefix", index, field="body", prefix="r", filter=dict(allowed_ids=["b"])) == [
        dict(term="red", documents=1, occurrences=1), dict(term="rose", documents=1, occurrences=1)]
    assert value("fast-field-values", index, field="price", ids=["b", "c", "a"]) == [
        {"I64": {"value": 950 - 2**63}}, None, {"I64": {"value": 950 - 2**63}}]
    rows = stream("postings", index, **red)
    assert rows == [dict(id="a", frequency=2, positions=[0, 2]),
                    dict(id="b", frequency=1, positions=[0])]
    assert stream("visit_postings", index, field="body", term="RED") == []
    vector = value("term-vector", index, id="a", fields=["body"])
    assert vector["tokens"] == 3 and vector["terms"][1]["positions"] == [0, 2]
    pair = value("document-similarity", index, left="a", right="b")
    assert pair["shared_terms"] == 1 and 0 < pair["score"] < 1
    for kind, field in [("keyword", "team"), ("number", "price")]:
        result = value("collapse", index, kind=kind, field=field)
        assert result["total"] == 3 and result["groups"] == len(result["hits"]) == 1
        filtered = value("collapse", index, kind=kind, field=field, query=dict(allowed_ids=["a"]))
        assert filtered["total"] == 1 and [hit["id"] for hit in filtered["hits"]] == ["a"]
    pages = stream("search-after", index, limit=1)
    assert len(pages) == 3 and all(p["total"] == 3 for p in pages)
    assert [p["hits"][0] for p in pages] == value("search", index)["hits"]
    assert stream("search-after", index, limit=0) == [value("search", index, limit=0)]
    assert stream("search-after", index, allowed_ids=[]) == [value("search", index, allowed_ids=[])]
    invoke("typed-clause", data=dict(price, value={"I64": {"value": 950}}), reject=True)
    invoke("typed-document", index, data={}, reject=True)
    invoke("term-vector", index, data={"id": "gone"}, reject=True)
    invoke("search-after", index, data={"offset": 1}, reject=True)
    invoke("collapse", index, data={"kind": "invalid", "field": "team"}, reject=True)
    invoke("postings", index, data={"field": "body", "term": ""}, reject=True)
    invoke("terms", index, data="{", reject=True)
    invoke("commit-with-payload", index, data=dict(batch=dict(deletes=["a"])), reject=True)
    assert value("commit-with-payload", index, batch=dict(deletes=["a"]), payload="p2") == dict(generation=2)
    assert value("payload", index) == "p2"
    invoke("get", index, "a", reject=True)


def check_file_receipts(root, closed):
    model = root + "/lost.thl"
    training = dict(documents=["blue", "green"])
    diagnostic = closed("train-model", model, data=training)
    identity = value("model-info", model)["model"]
    assert diagnostic == f"th: train-model saved model {identity} but could not write the receipt to stdout\n"
    assert closed("model-info", model) == "th: I/O failure\n"
    assert closed("train-model", root + "/missing/model.thl", data=training) == "th: I/O failure\n"

    index, graph = root + "/vectors-for-graph", root + "/lost.ann"
    schema = dict(fields=[dict(name="dense", kind="Bytes", indexed=False, stored=True, fast=True)])
    space = dict(field="dense", model="v1")
    vector = dict(space, values=[1, 0])
    options = dict(space, dimensions=2)
    value("commit-vectors", index, schema=schema, documents=[dict(id="a", embeddings=[vector])])
    assert closed("build-ann", index, graph, data=options) == (
        "th: build-ann saved the graph for index generation 1 but could not write the receipt to stdout\n")
    assert closed("ann-knn", index, graph, data=dict(query=dict(embedding=vector))) == "th: I/O failure\n"
    assert closed("build-ann", index, root + "/missing/graph.ann", data=options) == "th: I/O failure\n"
    value("commit-vectors", index, schema=schema, documents=[dict(id="b", embeddings=[vector])])
    assert closed("sync-ann", index, graph) == (
        "th: sync-ann saved the graph for index generation 2 but could not write the receipt to stdout\n")
    # A query would refresh a stale graph in memory. A second sync proves the first persisted both vectors.
    assert value("sync-ann", index, graph) == dict(
        generation=2, vectors=2, changes=dict(upserts=0, deletes=0, unchanged=2))
    assert value("verify", index)["generation"] == 2

    # Allow staging and rename, but deny the read-only directory open for fsync.
    directory = root + "/unsynced"
    os.mkdir(directory)
    model, graph = directory + "/topics.thl", directory + "/graph.ann"
    try:
        os.chmod(directory, 0o300)
        if os.access(directory, os.R_OK):  # Privileged callers can bypass the mode bits.
            return
        assert closed("train-model", model, data=training) == (
            "th: model replaced but directory sync failed; check the model ID with th model-info\n")
        diagnostic = "th: graph replaced but directory sync failed; sync or rebuild the graph from the index\n"
        assert closed("build-ann", index, graph, data=options) == diagnostic
        assert closed("sync-ann", index, graph) == diagnostic
    finally:
        os.chmod(directory, 0o700)
    assert value("model-info", model)["model"] == identity
    assert value("sync-ann", index, graph)["changes"]["unchanged"] == 2


def check_write_receipts(root):
    events = root + "/lost-receipt"
    event = dict(Plain=dict(document=dict(id="", stored="opened")))
    request = dict(documents=[event], expected_generation=0, payload="offset:1")

    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as out:
        def closed(*args, data=None):
            raw = "" if data is None else json.dumps(data)
            result = subprocess.run([sys.argv[1], *args], input=raw, text=True,
                                    stdout=out, stderr=subprocess.PIPE, timeout=10)
            assert result.returncode == 1, result
            return result.stderr

        assert closed("append", events, data=request) == (
            "th: append succeeded at generation 1 but could not write the receipt to stdout\n")
        snapshot = value("verify", events)
        assert (snapshot["generation"], snapshot["documents"], value("payload", events)) == (1, 1, "offset:1")
        header, = value("headers", events)
        assert value("get", events, header["id"])["stored"] == "opened"
        # A caller that resends the original guard cannot append the event twice.
        assert closed("append", events, data=request).startswith("th: stale writer;")
        assert value("verify", events) == snapshot
        assert closed("commit-with-payload", events, data=dict(batch=dict(deletes=["other"]), payload="offset:2")) == (
            "th: commit-with-payload succeeded at generation 2 but could not write the receipt to stdout\n")
        assert value("payload", events) == "offset:2"

        # A skipped merge has no publication to acknowledge.
        assert value("maintain", events) is None
        assert closed("maintain", events) == "th: I/O failure\n"
        assert value("maintain-report", events) == {
            "status": "Ineligible", "base_generation": 2, "selected": 0, "staged": 0, "generation": None}
        assert closed("maintain-report", events) == "th: I/O failure\n"
        for i in range(6):
            value("commit", events, documents=[dict(id=f"doc{i}")])
        assert closed("maintain", events) == (
            "th: maintain succeeded at generation 9 but could not write the receipt to stdout\n")
        merged = value("verify", events)
        assert (merged["generation"], merged["segments"], merged["documents"]) == (9, 1, 7)
        for i in range(7):
            value("commit", events, documents=[{"id": f"doc{i}"}])
        assert value("maintain-report", events) == {
            "status": "Published", "base_generation": 16, "selected": 8, "staged": 1, "generation": 17}
        assert value("payload", events) == "offset:2"
        for i in range(7):
            value("commit", events, deletes=[f"doc{i}"])
        assert closed("maintain-report", events) == (
            "th: maintain-report succeeded at generation 25 but could not write the receipt to stdout\n")
        assert value("verify", events)["generation"] == 25

        passages = root + "/lost-passages"
        batch = dict(scope="chat", model="v1", dimensions=2, sources=[
            dict(id="a", messages=[dict(id="m1", role="user", text="tea")])])
        vector = dict(source="a", ordinal=0, text="tea", values=[1, 0])
        # The second request reuses the same generation without publishing again.
        for data in (dict(batch=batch, vectors=[vector]), dict(batch=batch)):
            assert closed("commit-passages", passages, data=data) == (
                "th: commit-passages succeeded at generation 1 but could not write the receipt to stdout\n")
            assert value("verify", passages)["generation"] == 1

        check_file_receipts(root, closed)


def check_append(root):
    plain = root + "/events"
    event = dict(Plain=dict(document=dict(id="", stored="one")))
    receipt = value("append", plain, documents=[event, event], expected_generation=0, payload="2")
    first, second = receipt["ids"]
    assert first != second and receipt["generation"] == 1
    for key in receipt["ids"]:
        assert value("get", plain, key)["stored"] == "one"
    for args in (dict(documents=[]), dict(documents=[event], expected_generation=0),
                 dict(documents=[event, dict(Plain=dict(document=dict(id=first)))])):
        invoke("append", plain, data=dict(args, payload="wrong"), reject=True)
    assert value("stats", plain)["generation"] == 1 and value("payload", plain) == "2"
    more = value("append", plain, documents=[event], expected_generation=1)
    assert more["generation"] == 2 and more["ids"][0] not in receipt["ids"]
    assert value("payload", plain) == "2" and value("count", plain) == dict(total=3)
    typed = root + "/typed-events"
    schema = dict(fields=[dict(name="name", kind="Keyword", required=True)])
    fields = [dict(name="name", value=dict(Keyword=dict(value="shared")))]
    inputs = [dict(Typed=dict(document=dict(id="", fields=fields))),
              dict(Json=dict(source='{"name":"shared"}'))]
    ids = value("append", typed, schema=schema, documents=inputs)["ids"]
    assert len(set(ids)) == 2
    for key in ids:
        assert value("get-typed", typed, key)["fields"] == fields
    invoke("append", typed, data=dict(schema=schema, documents=[inputs[0], dict(Json=dict(source="{}"))]), reject=True)
    assert value("stats", typed)["generation"] == 1


def check_vector_frames(root):
    schema = dict(fields=[dict(name="dense", kind="Bytes", indexed=False, stored=True, fast=True)])
    vector = dict(field="dense", model="v1", values=[1, 0])
    index = root + "/frames"
    value("commit-vectors", index, schema=schema, documents=[dict(id="a", embeddings=[vector])])
    raw = value("get-typed", index, "a")
    raw["id"] = "b"
    wrong = dict(id="c", embeddings=[dict(vector, values=[1, 0, 0])])
    for pair in [[raw, wrong], [wrong, raw]]:
        invoke("commit-vectors", index, data=dict(schema=schema, documents=pair), reject=True)
        assert value("verify", index)["generation"] == 1
    valid = dict(id="c", embeddings=[vector])
    assert value("commit-vectors", index, schema=schema, documents=[raw, valid])["generation"] == 2
    assert value("knn", index, embedding=vector)["total"] == 3
    for version, mode in enumerate(("F64", "F32", "I8"), 1):
        doc = dict(id=mode, embeddings=[dict(vector, values=[-1, 0.1])])
        value("commit-vectors", index, schema=schema, storage=mode, documents=[doc])
        frame = value("get-typed", index, mode)["fields"][0]["value"]["Bytes"]["value"]
        assert frame[:4] == [84, 72, 86, version]
    invoke("commit-vectors", index, data=dict(schema=schema, storage="I4", deletes=["a"]), reject=True)
    assert value("verify", index)["generation"] == 5
    assert value("knn", index, embedding=vector, min_cosine=0)["total"] == 3
    assert value("knn", index, embedding=vector)["total"] == 6
    invoke("knn", index, data=dict(embedding=vector, min_cosine=1.1), reject=True)
    modes = ("F64", "F32", "I8")
    frames = [value("get-typed", index, mode) for mode in modes]
    original = value("knn", index, embedding=vector)["hits"]
    assert value("compact", index)["generation"] == 6
    assert value("verify", index)["documents"] == 6
    assert [value("get-typed", index, mode) for mode in modes] == frames
    assert value("knn", index, embedding=vector)["hits"] == original
    # An explicit batch mode applies only to supplied coordinates, never raw fields.
    raw = dict(frames[-1], id="copy")
    value("commit-vectors", index, schema=schema, storage="F32", documents=[raw, valid])
    assert value("get-typed", index, "copy") == raw


def check_notes(index):
    text = "How many cases for R8-4?"
    clauses = json.loads(invoke("question-clauses", data=dict(text=text)))
    assert all(c["field"] == "body" and c["kind"] == "raw_term" for c in clauses)
    assert [c["text"] for c in clauses][:6] == ["how", "many", "cases", "for", "r8", "4"]
    assert clauses[0]["boost"] < clauses[2]["boost"]
    schema = dict(fields=[dict(name="body", kind="Text")])
    docs = [dict(id=k, fields=[dict(name="body", value=dict(Text=dict(value=v)))])
            for k, v in [("a", "R8-4: six cases."), ("b", "R8-4: 6 kg.")]]
    value("commit-typed", index, schema=schema, documents=docs)
    for key, decision in (("a", "Show"), ("b", "MissingValue")):
        result = value("search-notes", index, lexical=dict(clauses=clauses, allowed_ids=[key]),
                       evidence=dict(text=text), k=1, window=2)
        assert result["answer"] == decision and result["candidates"] == 1
        assert result["hits"][0]["id"] == key and result["hits"][0]["vector"] is None
    extra = value("support-clauses", text="What color are canvas bags?")
    pairs = [c for c in extra if c["kind"] == "raw_phrase"]
    assert any(p["terms"] == ["canvas", "bags"] and p["slop"] == 2 for p in pairs)
    for key, decision in (("a", "Show"), ("b", "MissingValue")):
        result = value("search-notes", index,
                       lexical=dict(clauses=value("support-clauses", text=text), allowed_ids=[key]),
                       evidence=dict(text=text, intent="Support"), k=1, window=2)
        assert result["answer"] == decision and result["hits"][0]["id"] == key
    serial = "What is the confirmed serial number of the phone?"
    extra = dict(id="c", fields=[dict(name="body", value=dict(Text=dict(value="Confirmed phone has 2 cameras.")))])
    value("commit-typed", index, schema=schema, documents=[extra])
    for intent, decision in (("Auto", "Show"), ("Support", "MissingValue")):
        result = value("search-notes", index,
                       lexical=dict(clauses=value("support-clauses", text=serial), allowed_ids=["c"]),
                       evidence=dict(text=serial, intent=intent), k=1, window=2)
        assert result["answer"] == decision and result["hits"][0]["id"] == "c", result
    invoke("support-clauses", data=dict(text=""), reject=True)
    invoke("support-clauses", data=dict(text="word " * 257), reject=True)
    invoke("search-notes", index, data=dict(lexical={}, evidence=dict(text=text), k=2, window=1), reject=True)
    invoke("question-clauses", data=dict(text=" "), reject=True)
    invoke("question-clauses", data=dict(text="word " * 257), reject=True)
    invoke("question-clauses", data=dict(text=" " * 8192 + "a"), reject=True)


def check_ann_and_suggestions(root):
    index, graph = root + "/books", root + "/books.ann"
    schema = dict(fields=[dict(name="body", kind="Text"),
                          dict(name="dense", kind="Bytes", indexed=False, stored=True, fast=True)])
    space = dict(field="dense", model="v1")

    def book(key, text, coords):
        return dict(id=key, fields=[dict(name="body", value=dict(Text=dict(value=text)))],
                    embeddings=[dict(space, values=coords)])

    value("commit-vectors", index, schema=schema, documents=[
        book("a", "summer reading", [1, 0]), book("b", "summer reading", [0, 1])])
    options = dict(space, dimensions=2)
    invoke("build-ann", index, graph + ".txt", data=options, reject=True)
    assert value("build-ann", index, graph, **options) == dict(
        generation=1, vectors=2, changes=dict(upserts=2, deletes=0, unchanged=0))
    query = dict(embedding=dict(space, values=[1, 0]), k=2)
    cutoff = dict(query, min_cosine=0.1)
    assert value("ann-knn", index, graph, query=cutoff)["candidates"] == 1
    mixed = dict(cutoff, lexical=dict(clauses=[dict(field="body", text="summer")]))
    page = value("ann-hybrid", index, graph, query=mixed)
    assert page == value("hybrid", index, **mixed)
    assert page["hits"][1]["id"] == "b" and page["hits"][1]["vector"] is None
    invoke("ann-knn", index, graph, data=dict(query=query, search=dict(ef=1)), reject=True)
    typo = dict(field="body", text="sumemr rea")
    suggestion, = value("suggest", index, **typo)
    assert (suggestion["text"], suggestion["edits"], suggestion["documents"]) == ("summer reading", 1, 2)
    page = value("typo-search", index, **typo, allowed_ids=["b"])
    assert page["total"] == 1 and page["hits"][0]["id"] == "b"
    spelling = dict(field="body", text="sumemr")
    assert value("spelling-search", index, **spelling)["total"] == 2
    invoke("suggest", index, data=dict(typo, max_edits=3), reject=True)
    invoke("typo-search", index, data=dict(typo, field="dense"), reject=True)
    invoke("spelling-search", index, data=dict(spelling, max_alternatives=0), reject=True)

    value("commit-vectors", index, schema=schema, deletes=["a"], documents=[book("b", "winter", [1, 0])])
    assert value("suggest", index, **typo) == []
    assert value("typo-search", index, **typo) == dict(generation=2, total=0, hits=[])
    assert value("spelling-search", index, **spelling)["total"] == 0
    # Queries refresh the stale graph in memory, leaving both changes for the first sync.
    assert value("ann-knn", index, graph, query=query, search=dict(ef=2, rerank=False)) == dict(
        generation=2, candidates=1, breadth=1, exact_fallback=False, hits=[dict(id="b", score=1)])
    hybrid = dict(query, lexical=dict(clauses=[dict(field="body", text="winter")]))
    assert value("ann-hybrid", index, graph, query=hybrid) == value("hybrid", index, **hybrid)
    for changes in (dict(upserts=1, deletes=1, unchanged=0), dict(upserts=0, deletes=0, unchanged=1)):
        assert json.loads(invoke("sync-ann", index, graph, data="")) == dict(
            generation=2, vectors=1, changes=changes)


def check_passages(root):
    index, graph = root + "/passages", root + "/passages.ann"
    messages = [dict(id="m1", role="user", text="café"), dict(id="m2", role="assistant", text="tea")]
    chunks = value("split-passages", messages=messages)
    assert chunks == [dict(ordinal=0, text="café\ntea", parts=[
        dict(message_id="m1", role="user", start=0, end=5),
        dict(message_id="m2", role="assistant", start=0, end=3)])]
    assert [c["text"] for c in value("split-passages", messages=messages, options=dict(max_messages=1))] == ["café", "tea"]

    batch = dict(scope="chat", model="v1", dimensions=2, sources=[
        dict(id="a", messages=messages), dict(id="b", messages=[dict(id="m3", role="user", text="coffee")])])
    plan = value("plan-passages", index, **batch)
    assert plan["generation"] == 0
    assert sorted(plan["inputs"], key=lambda p: p["source"]) == [
        dict(source="a", ordinal=0, text=chunks[0]["text"]), dict(source="b", ordinal=0, text="coffee")]
    vectors = [dict(p, values=[1, 0] if p["source"] == "a" else [0, 1]) for p in plan["inputs"]]
    bad = [vectors[:1], vectors + vectors[:1], vectors[::-1]]
    for change in (dict(source="wrong"), dict(ordinal=1), dict(text=vectors[0]["text"] + " ")):
        bad.append([dict(vectors[0], **change), vectors[1]])
    bad.append([vectors[0], dict(vectors[1], text="wrong")])
    for bindings in bad:
        invoke("commit-passages", index, data=dict(batch=batch, vectors=bindings), reject=True)
    receipt = value("commit-passages", index, batch=batch, expected_generation=0, vectors=vectors)
    assert (receipt["generation"], receipt["encoded"], receipt["upserts"]) == (1, 2, 2)
    assert value("plan-passages", index, **batch)["inputs"] == []
    invoke("commit-passages", index, data=dict(batch=batch, expected_generation=0), reject=True)

    lexical = dict(scope="chat", lexical=dict(clauses=[dict(field="body", text="tea")]))
    hit, = value("search-passages", index, **lexical)["hits"]
    assert hit["source"] == "a" and hit["passage"] == chunks[0]
    space = dict(field="dense", model="v1")
    query = dict(scope="chat", embedding=dict(space, values=[0, 1]), k=1, window=2)
    assert value("search-passages", index, **query)["hits"][0]["source"] == "b"
    value("build-ann", index, graph, **space, dimensions=2)
    with open(graph, "rb") as f:
        original = f.read()

    edit = dict(batch, deletes=["b"], sources=[dict(id="a", messages=[dict(messages[0], text="juice")])])
    change, = value("plan-passages", index, **edit)["inputs"]
    assert change == dict(source="a", ordinal=0, text="juice")
    receipt = value("commit-passages", index, batch=edit, vectors=[dict(change, values=[0, 1])])
    assert receipt["generation"] == 2 and receipt["deletes"] >= 1
    assert value("search-passages", index, **lexical)["hits"] == []
    page = value("ann-passages", index, graph, query=query)
    assert page["generation"] == 2
    hit, = page["hits"]
    assert hit["source"] == "a" and hit["passage"]["text"] == "juice"
    assert "second_match" not in hit
    pair = dict(batch, sources=[dict(id="a", messages=[dict(messages[0], text="juice"),
                                                       dict(id="m4", role="user", text="lemon")])])
    delta, = value("plan-passages", index, **pair)["inputs"]
    assert delta == dict(source="a", ordinal=1, text="lemon")
    receipt = value("commit-passages", index, batch=pair, vectors=[dict(delta, values=[1, 0])],
                    expected_generation=2)
    assert receipt["encoded"] == receipt["reused"] == 1
    both = dict(query, second_match=True, context=0)
    page = value("ann-passages", index, graph, query=both, search=dict(ef=1))
    assert not page["exact_fallback"] and page == value("search-passages", index, **both)
    hit, = page["hits"]
    assert hit["passage"]["text"] == "juice" and not hit["after"]
    assert hit["second_match"]["passage"]["text"] == "lemon"
    assert hit["second_match"]["score"] == 0
    with open(graph, "rb") as f:
        assert f.read() == original


def check_semantic(root):
    model, index = root + "/topics.thl", root + "/topics"
    training = [item + " pedals road commute" for item in ("bike", "bicycle", "cycling", "cyclist")]
    training += [item + " harbor ocean tide" for item in ("boat", "ship", "ferry", "sailing")]
    info = value("train-model", model, documents=training, options=dict(dimensions=2, iterations=24))
    assert info["terms"] == 14 and info["dimensions"] == 2 and info["model"].startswith("lsa-v1:")
    assert value("model-info", model) == info
    embedding = value("encode-text", model, text="bicycle")
    assert embedding["model"] == info["model"] and len(embedding["values"]) == 2
    assert value("encode-text", model, text="skateboard") is None
    schema = dict(fields=[dict(name="body", kind="Text"),
                          dict(name="dense", kind="Bytes", indexed=False, stored=True, fast=True)])
    docs = [dict(id=word, fields=[dict(name="body", value=dict(Text=dict(value=word)))])
            for word in ("cycling", "sailing", "skateboard")]
    receipt = value("commit-text", index, model, batch=dict(schema=schema, documents=docs))
    assert receipt == dict(generation=1, embedded=2, model=info["model"])
    invoke("commit-text", index, model, data=dict(batch=dict(schema=schema, documents=docs + [dict(id="bad")])),
           reject=True)
    assert value("verify", index)["generation"] == 1
    assessed = value("search-text", index, model, text="skateboard", fusion="Relative", evidence="Support", answer={})
    assert assessed["answer"] == "NoVector" and assessed["hits"][0]["id"] == "skateboard"
    invoke("search-text", index, model, data=dict(text="skateboard", answer={}), reject=True)
    for generation in (1, 2):
        hits = value("search-text", index, model, text="bicycle", k=1)["hits"]
        assert len(hits) == 1 and hits[0]["id"] == "cycling" and hits[0]["vector"]["score"] > .99
        assert value("knn", index, embedding=embedding, k=1)["hits"][0]["id"] == "cycling"
        fallback = value("search-text", index, model, text="skateboard")
        assert fallback["generation"] == generation and fallback["candidates"] == 1
        assert fallback["hits"][0]["id"] == "skateboard" and fallback["hits"][0]["vector"] is None
        assert value("search-text", index, model, text="skateboard", lexical_weight=0)["hits"] == []
        if generation == 1:
            assert value("compact", index)["generation"] == 2
    changed = value("train-model", model, documents=["bicycle", "cycling"])
    assert changed["model"] != info["model"]
    assert value("search-text", index, model, text="bicycle", lexical_weight=0)["hits"] == []
    with open(model, "r+b") as f:
        f.truncate(20)
    invoke("model-info", model, reject=True)
    assert value("verify", index)["documents"] == 3


with TemporaryDirectory() as root:
    check_vector_frames(root)
    check_notes(root + "/notes")
    check_ann_and_suggestions(root)
    check_passages(root)
    check_semantic(root)
    check_append(root)
    check_write_receipts(root)
    check_stdio()
    check_text()
    check_filters()
    check_typed(root + "/typed")
    check_import_json(root + "/import")
    check_fast_json(root + "/json")
    check_multiple(root + "/multiple")
    check_tree(root + "/tree")
    check_field_preview(root + "/preview")
    check_index_parse(root + "/index_parse")
    check_collectors(root + "/collectors")
    check_text_options(root + "/text_options")
    check_repeated_text(root + "/repeated")
    check(root + "/index")
print("CLI tools passed")
