"""Optional: python3 -ISB tests/record_options_conformance.py ./th --binding "$TANTIVY_PATH"."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


OPTIONS = ("basic", "freq", "position")
FIELDS = {mode + suffix: dict(index_option=mode, fieldnorms=norms)
          for mode in OPTIONS for suffix, norms in [("", True), ("off", False)]}
FIELDS["inherited"] = {}
SCHEMA = dict(retain_source=True, fields=[
    dict(name=f, kind="Text", multiple=True, **opts) for f, opts in FIELDS.items()
])
LIMIT = 100


def documents():
    rows = dict(short=["A"], pair=["a bee"], double=["a a"], repeated=["a", "a"],
                variants=["a bee a bear"], split=["a", "bee"], gap=["a", "", "bee"],
                twice=["a bee a bee"],
                long=["a " + "x " * 44], empty=[""], missing=[], gone=["a a a bee"])
    docs = {key: {f: values for f in FIELDS} if values else {} for key, values in rows.items()}
    docs["mixed"] = dict(basic=["a bee"], freqoff=["a a"], position=["bee"], inherited=["a"])
    docs["partial"] = dict(freq=["a bee"], positionoff=["a bee"], inherited=["bear"])
    return docs


def reference_schema(tv):
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    for f, opts in FIELDS.items():
        builder.add_text_field(f, index_option=opts.get("index_option", "position"))
    # Tantivy 0.26.2 exposes fieldnorms only through its schema serialization hook.
    restore, (state,) = builder.build().__reduce__()
    for field in state["inner"]:
        if FIELDS.get(field["name"], {}).get("fieldnorms") is False:
            field["options"]["indexing"]["fieldnorms"] = False
    return restore(state)


def cases(tv, schema, index, searcher):
    q = tv.Query

    def check(request, make, *, reject=False):
        try:
            page = searcher.search(make(), limit=LIMIT)
        except ValueError as exc:
            if not reject or "does not have positions indexed" not in str(exc):
                raise
            return request, None
        if reject:
            raise ValueError(f"Tantivy unexpectedly accepted {request}")
        scores = {searcher.doc(addr).get_first("id"): score for score, addr in page.hits}
        if len(scores) != page.count:
            raise ValueError(f"incomplete Tantivy results for {request}")
        return request, scores

    for field in [*FIELDS, None]:
        target = dict(field=field) if field else {}
        fields = [field] if field else list(FIELDS)
        positional = [f for f in fields if FIELDS[f].get("index_option", "position") == "position"]

        def direct(kind, **kwargs):
            return dict(clauses=[dict(**target, kind=kind, **kwargs)])

        def union(make, names=fields):
            if len(names) == 1:
                return make(names[0])
            return q.boolean_query([(tv.Occur.Should, make(f)) for f in names])

        for mode in [None, *OPTIONS]:
            opts = dict(index_option=mode) if mode else {}
            for kind, text in [("term", "A"), ("raw_term", "a")]:
                yield check(direct(kind, text=text, **opts),
                            lambda: union(lambda f: q.term_query(schema, f, "a", **opts)))
        yield check(direct("raw_term", text="A"), lambda: union(lambda f: q.term_query(schema, f, "A")))
        yield check(direct("phrase", text="A"), lambda: union(lambda f: q.term_query(schema, f, "a")))

        # A specified nonpositional field must actually fail in the binding.
        names = positional or fields
        yield check(direct("phrase", text="A bee"),
                    lambda: union(lambda f: q.phrase_query(schema, f, ["a", "bee"]), names),
                    reject=not positional)
        yield check(direct("phrase", text="a bee", slop=1, tantivy_slop=True),
                    lambda: union(lambda f: q.phrase_query(schema, f, ["a", "bee"], 1), names),
                    reject=not positional)
        for offset in (2, 3):
            yield check(direct("raw_phrase", terms=["a", "bee"], positions=[0, offset]),
                        lambda: union(lambda f: q.phrase_query(schema, f, [(0, "a"), (offset, "bee")]), names),
                        reject=not positional)
        yield check(direct("phrase_prefix", text="a be"),
                    lambda: union(lambda f: q.phrase_prefix_query(schema, f, ["a", "be"]), names),
                    reject=not positional)
        if field:
            for terms in (["a", "bee"], ["a", "be.*"], ["a.*", "be.*"], ["a", "a"],
                          [".*", ".*"], ["a", "be.*", "a"], ["missing", "be.*"]):
                request = direct("regex_phrase", terms=terms)
                request["tantivy_regex_phrase"] = True
                yield check(request, lambda: q.regex_phrase_query(schema, field, terms),
                            reject=not positional)
            for offset in (2, 3):
                request = direct("regex_phrase", terms=["a", "be.*"], positions=[0, offset])
                request["tantivy_regex_phrase"] = True
                yield check(request, lambda: q.regex_phrase_query(schema, field, [(0, "a"), (offset, "be.*")]),
                            reject=not positional)
            boosted = direct("regex_phrase", terms=["a", "be.*"], boost=1.5)
            boosted["tantivy_regex_phrase"] = True
            yield check(boosted,
                        lambda: q.boost_query(q.regex_phrase_query(schema, field, ["a", "be.*"]), 1.5),
                        reject=not positional)

        prefix = field + ":" if field else ""
        for text in ["A", '"A"', '"A bee"', '"A be"*', "a-bee"]:
            syntax = prefix + text
            yield check(dict(text=syntax), lambda: index.parse_query(syntax, list(FIELDS)),
                        reject=not positional and text not in ("A", '"A"'))

        # Check the parser divergence independently of direct query scoring.
        syntax = prefix + '"be"*'
        try:
            index.parse_query(syntax, list(FIELDS))
        except ValueError as exc:
            if "does not produce at least two terms" not in str(exc):
                raise
        else:
            raise ValueError(f"Tantivy unexpectedly parsed {syntax}")

        for request in [direct("phrase_prefix", text="be"), direct("raw_phrase_prefix", terms=["be"]),
                        dict(text=syntax)]:
            yield check(request, lambda: union(lambda f: q.phrase_prefix_query(schema, f, ["be"])))
        yield check(direct("phrase_prefix", text="be", boost=1.5),
                    lambda: union(lambda f: q.boost_query(q.phrase_prefix_query(schema, f, ["be"]), 1.5)))

    for defaults in [["basic", "freqoff"], ["basic", "positionoff"]]:
        yield check(dict(text='"a bee"', options=dict(default_fields=defaults)),
                    lambda: index.parse_query('"a bee"', defaults), reject="positionoff" not in defaults)


def reference(tv):
    schema = reference_schema(tv)
    docs = documents()
    for generation in (1, 2, 3):
        if generation == 2:
            writer.delete_documents_by_term("id", "gone")
            del docs["gone"]
        else:
            # Compaction discards deleted postings and their corpus statistics.
            index = tv.Index(schema)
            writer = index.writer(num_threads=1)
            for key, row in docs.items():
                doc = tv.Document(id=key)
                for f, values in row.items():
                    for value in values:
                        doc.add_text(f, value)
                writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        if searcher.num_docs != len(docs):
            raise ValueError(f"unexpected live count at generation {generation}")
        yield list(cases(tv, schema, index, searcher))
        if generation >= 2:
            writer.wait_merging_threads()


def run(th, root, snapshots):
    def cli(op, data=None, *args, expect_invalid=False):
        proc = subprocess.run([th, op, root, *args], input=json.dumps(data) if data else "",
                              text=True, capture_output=True, timeout=10)
        if expect_invalid:
            if (proc.returncode, proc.stdout, proc.stderr) != (
                    1, "", "th: invalid arguments, document or query\n"):
                raise ValueError(f"{gen} expected Invalid at {op} for {data}, got "
                                 f"{proc.returncode}: {proc.stdout!r} {proc.stderr!r}")
            return None
        if proc.returncode:
            raise ValueError(f"{gen} {op} {data}: {proc.stderr}")
        return json.loads(proc.stdout)

    docs = [dict(id=k, stored="", fields=[dict(name=f, value=dict(Text=dict(value=v)))
                                          for f, values in row.items() for v in values])
            for k, row in documents().items()]
    for gen, results in zip((1, 2, 3), snapshots, strict=True):
        if gen == 3:
            result = cli("compact")
        else:
            result = cli("commit-typed", dict(schema=SCHEMA, analyzer={}, documents=docs if gen == 1 else [],
                                              deletes=[] if gen == 1 else ["gone"]))
        if result["generation"] != gen:
            raise ValueError(f"expected generation {gen}: {result}")
        for request, expected in results:
            reject = expected is None
            if "text" in request:
                query = cli("parse-index", request, expect_invalid=reject)
                if reject:
                    continue
            else:
                query = request
            query = dict(query, limit=LIMIT, tantivy_stats=True, tantivy_norms=True)
            page = cli("search", query, expect_invalid=reject)
            if reject:
                continue
            ids = sorted(h["id"] for h in page["hits"])
            if page["generation"] != gen or page["total"] != len(expected) or ids != sorted(expected):
                raise ValueError(f"{gen} {request}: got {page}, expected {expected}")
            for hit in page["hits"]:
                score = expected[hit["id"]]
                if not math.isfinite(hit["score"]) or not math.isclose(
                        hit["score"], score, rel_tol=2e-5, abs_tol=1e-6):
                    raise ValueError(f"{gen} {request}: {hit} expected score {score}")
                if query.get("tantivy_regex_phrase") or request.get("text", "").endswith('"be"*'):
                    detail = cli("explain", query, hit["id"])
                    if not detail["matched"] or detail["score"] != hit["score"]:
                        raise ValueError(f"{gen} {request}: {hit} disagrees with {detail}")
        print(f"generation {gen}: {len(results)} cases")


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
