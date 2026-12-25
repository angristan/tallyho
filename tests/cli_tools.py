"""Exercise stdin, stdout and exit status: python3 -ISB tests/cli_tools.py ./th."""

import json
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


def check_text():
    help_text = invoke("--help")
    for op in ("search-after", "commit-typed", "get-typed", "schema", "analyzer",
               "typed-aggregate", "tokenize", "analyze-tokens", "parse", "parse-lenient",
               "commit-with-payload", "commit-typed-with-payload", "query-typed", "parse-typed",
               "fast-values", "fast-stats", "top-hits", "search-sorted", "numeric-buckets",
               "split-compounds", "shingles", "filter-buckets", "missing-bucket", "multi-terms",
               "multi-collect", "collect-facets", "facet-filter", "best-passage", "parse-typed-lenient",
               "similar-text", "aggregate-tree"):
        assert op in help_text
    tokens = value("tokenize", text="Red fox")
    assert tokens == value("analyze-tokens", text="Red fox")
    assert tokens[1] == dict(text="fox", start=4, end=7, position=1, position_length=1)
    raw = value("tokenize", text="Red fox", tokenizer=dict(kind="raw", lowercase=False))
    assert [t["text"] for t in raw] == ["Red fox"]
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

    highlights()
    value("compact", index)
    highlights()


def check_similar_text(index):
    text = [dict(name="body", value="Red fox red")]
    page = value("similar-text", index, text=text)
    assert page["total"] == 2 and {h["id"] for h in page["hits"]} == {"a", "b"}
    assert [h["id"] for h in value("similar", index, "a")["hits"]] == ["b"]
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
    invoke("fast-stats", index, data=dict(field="price"), reject=True)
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


with TemporaryDirectory() as root:
    check_text()
    check_filters()
    check_typed(root + "/typed")
    check_multiple(root + "/multiple")
    check_tree(root + "/tree")
    check_collectors(root + "/collectors")
    check_repeated_text(root + "/repeated")
    check(root + "/index")
print("CLI tools passed")
