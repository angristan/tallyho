"""Optional synthetic differential test. See docs/conformance.md."""

import argparse
from itertools import combinations, product
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def document(key, body, price=None, teams=()):
    return dict(id=key, text=[dict(name="body", value=body)],
                numbers=[] if price is None else [dict(name="price", value=price)],
                tags=[dict(name="team", value=t) for t in teams])


def batches():
    lines = (
        "red fox", "red fox red fox", "red fast fox", "fox red", "red forest",
        "red fork blue", "red red red", "blue fox", "blue red fox", "blue bird",
        "fox", "blue red", "red foxes", "blue red food", "red far far fox",
    )
    variants = ("abcd", "acbd", "badc", "abxd", "abc", "abxcd", "abcdtail",
                "acbdtail", "abxy", "axyz", "zabcd", "abcd", "unrelated")
    teams = [(), ("Amber",), ("blue",), ("amber", "green"), ("green",), ("red",),
             ("amber",), ("blue", "red")]
    docs = [document(f"d-{i}", line + " " + variants[i % len(variants)],
                     None if i % 7 == 0 else i % 11 - 5, teams[i % len(teams)])
            for i, line in enumerate(lines * 3)]
    # d-1 matches both fields, d-2 only the title. In d-10, "red" and
    # "fox" are in separate fields and must never form a phrase.
    for i, title in ((1, "blue red forest"), (2, "blue red fox blue red fog"),
                     (3, "red fork"), (7, "blue bird"), (10, "red")):
        docs[i]["text"].append(dict(name="title", value=title))
    docs.extend([document("D-1", "red fox sentinel", -1, ["blue"]),
                 document("d-100", "red fox " + "pad " * 89, 5, ["red"]),
                 document("repeat", "fox red blue fox blue red"),
                 document("reverse", "blue fox red fox red blue"),
                 document("offset", "red blue pad fox blue red blue fox")])
    yield dict(documents=docs, deletes=[])
    yield dict(documents=[document("d-1", "replacement blue", 17, ["green"]),
                          document("d-3", "replacement red fox")],
               deletes=["d-10", "D-1", "absent"])
    # Retire the entire second segment. One new row has no body field.
    yield dict(documents=[document("d-1", "blue red fox blue red sky", 1, ["red"]),
                          dict(id="missing-body", text=[], numbers=[], tags=[])],
               deletes=["d-3"])


def body(text, kind="term", **options):
    return dict(kind=kind, field="body", text=text, **options)


def tree(kind, clauses, **options):
    nodes = [dict(kind="leaf", clause=i) for i in range(len(clauses))]
    nodes.append(dict(kind=kind, children=list(range(len(clauses))), **options))
    return dict(clauses=clauses, nodes=nodes)


def cases(tv, index):
    q, schema = tv.Query, index.schema

    def term(word):
        return q.term_query(schema, "body", word)

    def single(name, clause, ref, scoring="constant"):
        return name, dict(clauses=[clause]), ref, scoring

    for word in ("red", "sentinel", "replacement", "absent"):
        yield single(word, body(word), term(word), "bm25")
    for boost in (0.0, 3.5):
        yield single(f"boost/{boost}", body("fox", boost=boost),
                     q.boost_query(term("fox"), boost), "bm25")
    red, fox, blue = map(term, ("red", "fox", "blue"))
    o = tv.Occur
    yield ("boolean", dict(clauses=[body("red", occur="must"), body("fox"),
                                    body("blue", occur="not")]),
           q.boolean_query([(o.Must, red), (o.Should, fox), (o.MustNot, blue)]), "bm25")
    leaves = [body("red"), body("fox"), body("blue")]
    yield ("minimum", tree("or", leaves, minimum=2),
           q.boolean_query([(o.Should, t) for t in (red, fox, blue)], 2), "bm25")
    for tie in (0.0, 0.25, 1.0):
        yield (f"dismax/{tie}", tree("dismax", leaves, tie_breaker=tie),
               q.disjunction_max_query([red, fox, blue], tie), "bm25")
    for boost in (0.0, 4.5):
        yield (f"constant/{boost}", tree("constant", [body("red")], boost=boost),
               q.const_score_query(red, boost), "constant")
    for words, slop in (("red fox", 0), ("red fox", 1), ("red red", 0)):
        yield single(f"phrase/{words}/{slop}", body(words, "phrase", slop=slop),
                     q.phrase_query(schema, "body", words.split(), slop), "bm25")
    yield single("phrase/gap", body("red fox", "phrase", positions=[0, 2]),
                 q.phrase_query(schema, "body", [(0, "red"), (2, "fox")]), "bm25")
    for words, gap in (("red fox", 1), ("red fox", 3), ("red red", 1),
                       ("red fox blue", 1), ("fox blue red", 2),
                       ("fox red fox", 1), ("blue fox red blue", 1)):
        offsets = [i * gap for i, _ in enumerate(words.split())]
        for slop in (1, 2, 3, 5, 255):
            yield single(f"slop/{words}/{gap}/{slop}",
                         body(words, "phrase", positions=offsets, slop=slop, tantivy_slop=True),
                         q.phrase_query(schema, "body", list(zip(offsets, words.split())), slop),
                         "bm25")
    yield single("phrase_prefix/gap", body("red fo", "phrase_prefix", positions=[0, 2]),
                 q.phrase_prefix_query(schema, "body", [(0, "red"), (2, "fo")]), "phrase_prefix")
    for prefix in ("red fo", "blue red fo", "red fox r", "red red r", "fo"):
        yield single(f"phrase_prefix/{prefix}", body(prefix, "phrase_prefix"),
                     q.phrase_prefix_query(schema, "body", prefix.split()), "phrase_prefix")
    yield single("prefix", body("fo", "prefix"), q.regex_query(schema, "body", "fo.*"))
    yield single("regex", body("fo(x|rk)", "regex"), q.regex_query(schema, "body", "fo(x|rk)"))
    yield single("raw_fuzzy_prefix", body("ab-cd", "raw_fuzzy_prefix", distance=1),
                 q.fuzzy_term_query(schema, "body", "ab-cd", 1, True, True))
    for prefix, distance, swaps in product((False, True), range(3), (False, True)):
        kind = "fuzzy_prefix" if prefix else "fuzzy"
        yield single(f"{kind}/{distance}/transpose={swaps}",
                     body("abcd", kind, distance=distance, transpose=swaps),
                     q.fuzzy_term_query(schema, "body", "abcd", distance, swaps, prefix))
    yield single("all", dict(kind="all"), q.all_query())
    yield single("none", dict(kind="none"), q.empty_query())
    for name in ("price", "team", "body"):
        yield single(f"exists/{name}", dict(kind="exists", field=name), q.exists_query(name))
    for key in ("d-1", "D-1", "d-10", "d-100"):
        yield single(f"id/{key}", dict(kind="id", text=key),
                     q.const_score_query(q.term_query(schema, "id", key, "basic"), 1.0))
    words = ["fox", "bird", "red", "absent", "fox"]
    term_set = dict(kind="term_set", field="body", terms=words)
    ref_set = q.term_set_query(schema, "body", words)
    yield single("term_set", term_set, ref_set)
    for lower, upper in product((True, False), repeat=2):
        flags = dict(include_lower=lower, include_upper=upper)
        suffix = ("[" if lower else "{") + "amber TO green" + ("]" if upper else "}")
        yield single(f"tag/{suffix}", dict(kind="tag_range", field="team",
                                          lower="amber", upper="green", **flags),
                     index.parse_query("team:" + suffix))
        yield single(f"price/{lower}/{upper}", dict(kind="number_range", field="price",
                                                    low=-2, high=2, **flags),
                     q.range_query(schema, "price", tv.FieldType.Integer, -2, 2, **flags))
    for bounds, syntax in ((dict(lower="green"), "[green TO *]"),
                           (dict(upper="amber"), "[* TO amber]")):
        yield single(f"tag/{syntax}", dict(kind="tag_range", field="team", **bounds),
                     index.parse_query("team:" + syntax))
    for lo, hi in ((0, None), (None, 0)):
        bounds = dict(low=lo) if hi is None else dict(high=hi)
        yield single(f"price/{lo}/{hi}", dict(kind="number_range", field="price", **bounds),
                     q.range_query(schema, "price", tv.FieldType.Integer, lo, hi))
    yield ("intersection", tree("and", [term_set, dict(kind="exists", field="price")]),
           q.boolean_query([(o.Must, ref_set), (o.Must, q.exists_query("price"))]), "constant")
    priced = dict(kind="number_range", field="price", low=0, boost=0.0, occur="must")
    positive = q.range_query(schema, "price", tv.FieldType.Integer, 0, None)
    yield ("filtered", dict(clauses=[priced, body("red", occur="must"),
                                    dict(kind="id", text="d-100", occur="not")]),
           q.boolean_query([(o.Must, q.boost_query(positive, 0.0)), (o.Must, red),
                            (o.MustNot, q.term_query(schema, "id", "d-100", "basic"))]), "bm25")
    nested = tree("or", [term_set, dict(kind="exists", field="price")])
    nested["nodes"].append(dict(kind="constant", children=[2], boost=2.5))
    union = q.boolean_query([(o.Should, ref_set), (o.Should, q.exists_query("price"))])
    yield "constant/union", nested, q.const_score_query(union, 2.5), "constant"
    yield from combined_cases(tv, index)


def combined_cases(tv, index):
    q, schema, o = tv.Query, index.schema, tv.Occur
    fields = ("body", "title")
    for prefix in ("red fo", "blue red fo"):
        refs = [(o.Should, q.phrase_prefix_query(schema, field, prefix.split()))
                for field in fields]
        clause = dict(kind="phrase_prefix", text=prefix)
        yield (f"phrase_prefix/any_field/{prefix}", dict(clauses=[clause]),
               q.boolean_query(refs), "phrase_prefix")

    # Each matching field contributes once, even with duplicate set entries.
    words = ["bird", "forest", "fox", "fork", "bird"]
    sets = [dict(kind="term_set", field=field, terms=words) for field in fields]
    refs = [(o.Should, q.term_set_query(schema, field, words)) for field in fields]
    for minimum in (1, 2):
        yield (f"term_set/fields/{minimum}", tree("or", sets, minimum=minimum),
               q.boolean_query(refs, minimum), "constant_per_field")

    def team(value):
        return q.const_score_query(q.term_query(schema, "team", value, "basic"), 1.0)

    for value in ("Amber", "amber"):
        tag = dict(kind="tag", field="team", text=value)
        yield f"tag/exact/{value}", dict(clauses=[tag]), team(value), "constant"

    red = q.term_query(schema, "body", "red")
    title = q.term_query(schema, "title", "red")
    fox = q.term_query(schema, "body", "fox")
    nested = tree("dismax", [body("red"), dict(kind="term", field="title", text="red")],
                  tie_breaker=0.25)
    nested["clauses"].append(body("fox"))
    nested["nodes"].extend([dict(kind="leaf", clause=2),
                            dict(kind="dismax", children=[2, 3], tie_breaker=0.5)])
    inner = q.disjunction_max_query([red, title], 0.25)
    yield "dismax/nested", nested, q.disjunction_max_query([inner, fox], 0.5), "bm25"

    # Require the set without adding score. A missing team passes the exclusion.
    allowed = ["fox", "fork"]
    clauses = [body("red"), dict(kind="term_set", field="body", terms=allowed),
               dict(kind="tag", field="team", text="blue")]
    nodes = [dict(kind="leaf", clause=i) for i in range(3)]
    nodes.extend([dict(kind="constant", children=[1], boost=0.0),
                  dict(kind="not", children=[2]), dict(kind="and", children=[0, 3, 4])])
    required = q.const_score_query(q.term_set_query(schema, "body", allowed), 0.0)
    ref = q.boolean_query([(o.Must, red), (o.Must, required), (o.MustNot, team("blue"))])
    yield "filtered/set_except_team", dict(clauses=clauses, nodes=nodes), ref, "bm25"
    constant = dict(clauses=clauses, nodes=nodes + [dict(kind="constant", children=[5], boost=2.5)])
    yield "constant/set_except_team", constant, q.const_score_query(ref, 2.5), "constant"


def analytics(tv, index, searcher):
    query = tv.Query.term_query(index.schema, "body", "red")
    bounds = [{"to": 0}, {"from": 0, "to": 3}, {"from": 3}]
    spec = {"prices": {"range": dict(field="price", ranges=bounds)}}
    buckets = searcher.aggregate(query, spec)["prices"]["buckets"]
    ranges = [dict(key=str(i), **{k + "_value": v for k, v in span.items()})
              for i, span in enumerate(bounds)]
    expected = {}
    for bucket in buckets:
        span = {k: bucket[k] for k in ("from", "to") if k in bucket}
        expected[str(bounds.index(span))] = dict(count=bucket["doc_count"])
    yield dict(kind="range", field="price", ranges=ranges), expected
    for kind, field, params in (("terms", "team", {"size": 20}),
                                ("histogram", "price", {"interval": 3}),
                                ("stats", "price", {}), ("extended_stats", "price", {})):
        level = dict(kind=kind, field=field, **params)
        spec = {"result": {kind: dict(field=field, **params)}}
        result = searcher.aggregate(query, spec)["result"]
        if kind.endswith("stats"):
            keys = ["count", "min", "max", "avg", "sum"]
            if kind == "extended_stats":
                keys.extend(["variance", "std_deviation", "variance_sampling",
                             "std_deviation_sampling"])
            expected = {field: {k: result[k] for k in keys}}
        else:
            expected = {str(int(b["key"])) if kind == "histogram" else b["key"]:
                        dict(count=b["doc_count"]) for b in result["buckets"] if b["doc_count"]}
        yield level, expected


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(f"unexpected binding: {tv.__version__}")
    builder = tv.SchemaBuilder()
    builder.add_text_field("body", stored=True, fast=True)
    builder.add_text_field("title", stored=True, fast=True)
    for field in ("id", "team"):
        builder.add_text_field(field, stored=True, fast=True, tokenizer_name="raw", index_option="basic")
    builder.add_integer_field("price", indexed=True, fast=True)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for generation, batch in enumerate(batches(), 1):
        for key in batch["deletes"]:
            writer.delete_documents_by_term("id", key)
        for row in batch["documents"]:
            if generation > 1:
                writer.delete_documents_by_term("id", row["id"])
            doc = tv.Document(id=row["id"])
            for text in row["text"]:
                doc.add_text(text["name"], text["value"])
            for tag in row["tags"]:
                doc.add_text("team", tag["value"])
            for number in row["numbers"]:
                doc.add_integer("price", number["value"])
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        results = []
        for name, request, query, scoring in cases(tv, index):
            request.update(limit=100, tantivy_norms=True, tantivy_stats=True)
            result = searcher.search(query, limit=request["limit"], count=True)
            hits = [dict(id=searcher.doc(addr).get_first("id"), score=score)
                    for score, addr in result.hits]
            results.append((name, request, scoring, dict(total=result.count, hits=hits)))
        yield dict(results=results, analytics=list(analytics(tv, index, searcher)))
    writer.wait_merging_threads()


def scores(page):
    hits = page["hits"]
    values = {hit["id"]: hit["score"] for hit in hits}
    if len(values) != len(hits) or len(values) != page["total"]:
        raise ValueError(f"duplicate or incomplete hits: {len(values)}/{len(hits)}/{page['total']}")
    ranked = list(values.values())
    if not all(map(math.isfinite, ranked)) or ranked != sorted(ranked, reverse=True):
        raise ValueError("nonfinite or unsorted scores")
    return values


def compare(actual, expected, row):
    a, b = scores(actual), scores(expected)
    if a.keys() != b.keys():
        raise ValueError(f"missing={sorted(b.keys()-a.keys())} extra={sorted(a.keys()-b.keys())}")
    strict = inversions = tied = split = 0
    for x, y in combinations(a, 2):
        if a[x] == a[y] or b[x] == b[y]:
            tied += 1
            split += (a[x] == a[y]) != (b[x] == b[y])
        else:
            strict += 1
            inversions += b[x] < b[y]
    row.update(hits=len(a), strict_pairs=strict, inversions=inversions, tied_pairs=tied,
               tied_in_one=split, max_abs_delta=max((abs(a[k]-b[k]) for k in a), default=0))
    if inversions:
        raise ValueError(f"{inversions} strict rank reversals")
    if row["check_scores"]:
        for key in a:
            if not math.isclose(a[key], b[key], rel_tol=2e-5, abs_tol=1e-6):
                raise ValueError(f"{key}: score {a[key]} expected {b[key]}")


def check_buckets(buckets, expected):
    actual = {b["path"][0]: b for b in buckets if len(b["path"]) == 1}
    if len(actual) != len(buckets) or actual.keys() != expected.keys():
        raise ValueError(f"bucket paths {[b['path'] for b in buckets]} expected {list(expected)}")
    for path, metrics in expected.items():
        for key, value in metrics.items():
            got = actual[path][key]
            if not math.isclose(got, value, rel_tol=1e-10, abs_tol=1e-10):
                raise ValueError(f"{path}/{key}: {got} expected {value}")


def run(th, root, snapshots):
    def cli(op, data):
        proc = subprocess.run([th, op, root], input=json.dumps(data), text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{op} exited {proc.returncode}: {proc.stderr.strip()}")
        return json.loads(proc.stdout)

    rows = []
    for generation, (batch, snapshot) in enumerate(zip(batches(), snapshots, strict=True), 1):
        if cli("commit", batch)["generation"] != generation:
            raise ValueError("unexpected generation")
        for name, request, scoring, expected in snapshot["results"]:
            row = dict(generation=generation, case=name, scoring=scoring, check_scores=True)
            rows.append(row)
            try:
                page = cli("search", request)
                if page["generation"] != generation:
                    raise ValueError("stale generation")
                compare(page, expected, row)
                if cli("top", request) != page["hits"]:
                    raise ValueError("top and search disagree")
            except (ValueError, KeyError) as exc:
                row["error"] = str(exc)
        for level, expected in snapshot["analytics"]:
            row = dict(generation=generation, case="aggregate/" + level["kind"])
            rows.append(row)
            try:
                data = dict(query=dict(clauses=[body("red")], limit=1), aggregation=dict(levels=[level]))
                check_buckets(cli("aggregate", data), expected)
            except (ValueError, KeyError) as exc:
                row["error"] = str(exc)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    args = parser.parse_args()
    worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
    report = json.loads(subprocess.check_output(worker))
    with tempfile.TemporaryDirectory() as root:
        rows = run(args.th, root, report.pop("snapshots"))
    errors = [row for row in rows if "error" in row]
    print(json.dumps(dict(**report, checks=len(rows), failures=len(errors), rows=rows), allow_nan=False))
    for row in errors:
        print(f"{row['generation']} {row['case']}: {row['error']}", file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(dict(version=tantivy.__version__, snapshots=list(reference(tantivy))),
                         allow_nan=False))
    else:
        sys.exit(main())
