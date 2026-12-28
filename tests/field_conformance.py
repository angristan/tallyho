"""Optional synthetic differential test. See docs/testing/conformance.md#compare-field-analyzers-with-tantivy."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


SCHEMA = dict(retain_source=True, fields=[
    dict(name="title", kind="Text", multiple=True),
    dict(name="code", kind="Text", multiple=True,
         analyzer=dict(tokenizer=dict(kind="raw", lowercase=False))),
    dict(name="body", kind="Text", multiple=True,
         analyzer=dict(tokenizer=dict(kind="simple", stopwords=["the"]))),
])
FIELDS = sorted(f["name"] for f in SCHEMA["fields"])


def batches():
    yield dict(
        all=dict(title=["Red the Fox"], body=["Red the Fox"], code=["Red the Fox", "Red"]),
        split=dict(title=["Red", "Fox"], body=["Red", "Fox"], code=["Red", "", "Fox"]),
        gap=dict(title=["Red x Fox"], body=["Red x Fox"], code=["red"]),
        joined=dict(title=["THE Red Fox"], body=["THE Red Fox"], code=["Red Fox"]),
        repeat=dict(body=["Red Fox", "Red Fox"], code=["", "", "Red", "Red"]),
        stop=dict(title=["the"], body=["The"], code=["the"]),
        across=dict(body=["Red"], title=["Fox"]),
        gone=dict(body=["Red the Fox"], code=["Red", "Fox"]),
        missing={},
    ), []
    yield dict(all=dict(title=["Fox"], code=["red"]), missing=dict(body=["the Red Fox"]),
               new=dict(code=["Red the Fox", ""], title=["Red", "Red"])), ["gone"]
    yield None  # Compact.


def cases():
    for field in [*FIELDS, None]:
        target = dict(field=field) if field else {}
        for text in ["Red", "red", "Fox", "the"]:
            if text == "the" and field == "body":
                continue
            yield [dict(**target, text=text)]
        for text in ["Red Fox", "Red the Fox", "THE Red Fox", "the Red"]:
            yield [dict(**target, kind="phrase", text=text)]
        for text in ["Red", "red", "the"]:
            yield [dict(**target, kind="raw_term", text=text)]
        for terms in [["red", "fox"], ["Red", "Fox"]]:
            yield [dict(**target, kind="raw_phrase", terms=terms, positions=[0, 2])]
        if field in (None, "code"):
            yield [dict(**target, text="")]
            yield [dict(**target, kind="raw_term", text="")]
            yield [dict(**target, kind="raw_phrase", terms=["Red", "", "Fox"], positions=[0, 2, 4])]
    yield [dict(text="Red", occur="must"), dict(text="the", occur="must")]


def tokens(field, clause):
    if clause.get("kind") == "raw_phrase":
        return list(zip(clause["positions"], clause["terms"], strict=True))
    text = clause["text"]
    if field == "code" or clause.get("kind") == "raw_term":
        return [(0, text)]
    # The analyzed fixtures contain only ASCII words separated by spaces.
    words = [(i, w) for i, w in enumerate(text.lower().split()) if field != "body" or w != "the"]
    return [(i - words[0][0], w) for i, w in words]


def scores(tv, schema, searcher, clause):
    result = {}
    for field in [clause["field"]] if "field" in clause else FIELDS:
        words = tokens(field, clause)
        if not words:
            continue
        if len(words) == 1:
            query = tv.Query.term_query(schema, field, words[0][1])
        else:
            query = tv.Query.phrase_query(schema, field, words)
        page = searcher.search(query, limit=100)
        hits = {searcher.doc(addr).get_first("id"): score for score, addr in page.hits}
        if len(hits) != page.count:
            raise ValueError(f"incomplete Tantivy results for {field} {clause}")
        for key, score in hits.items():
            result[key] = result.get(key, 0) + score
    return result


def reference(tv):
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    for field, mode in [("title", "default"), ("code", "raw"), ("body", "stop")]:
        builder.add_text_field(field, tokenizer_name=mode)
    schema = builder.build()
    live = {}
    for gen, batch in enumerate(batches(), 1):
        if gen == 1 or batch is None:
            index = tv.Index(schema)
            analyzer = tv.TextAnalyzerBuilder(tv.Tokenizer.simple()).filter(tv.Filter.lowercase())
            index.register_tokenizer("stop", analyzer.filter(tv.Filter.custom_stopword(["the"])).build())
            writer = index.writer(num_threads=1)
        updates, deletes = batch or (live, [])
        if gen == 2:
            for key in [*updates, *deletes]:
                writer.delete_documents_by_term("id", key)
        for key in deletes:
            del live[key]
        live.update(updates)
        for key, fields in updates.items():
            doc = tv.Document(id=key)
            for field, values in fields.items():
                for value in values:
                    doc.add_text(field, value)
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        results = []
        for clauses in cases():
            # Multi-clause cases require every logical clause.
            parts = [scores(tv, schema, searcher, c) for c in clauses]
            ids = set.intersection(*(set(part) for part in parts))
            results.append((clauses, {k: sum(p[k] for p in parts) for k in ids}))
        yield results
        if gen >= 2:
            writer.wait_merging_threads()


def run(th, root, snapshots):
    def cli(op, data=None):
        proc = subprocess.run([th, op, root], input=json.dumps(data) if data else "",
                              text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{gen} {op} {data}: {proc.stderr}")
        return json.loads(proc.stdout)

    for gen, (batch, results) in enumerate(zip(batches(), snapshots, strict=True), 1):
        if batch:
            updates, deletes = batch
            docs = [dict(id=k, stored="", fields=[dict(name=f, value=dict(Text=dict(value=v)))
                                                  for f, values in row.items() for v in values])
                    for k, row in updates.items()]
            result = cli("commit-typed", dict(schema=SCHEMA, analyzer={}, documents=docs, deletes=deletes))
        else:
            result = cli("compact")
        if result["generation"] != gen:
            raise ValueError(f"expected generation {gen}: {result}")
        for clauses, expected in results:
            page = cli("search", dict(limit=100, clauses=clauses, tantivy_stats=True, tantivy_norms=True))
            ids = sorted(h["id"] for h in page["hits"])
            if page["generation"] != gen or page["total"] != len(expected) or ids != sorted(expected):
                raise ValueError(f"{gen} {clauses}: got {page}, expected {expected}")
            for hit in page["hits"]:
                score = expected[hit["id"]]
                if not math.isclose(hit["score"], score, rel_tol=2e-5, abs_tol=1e-6):
                    raise ValueError(f"{gen} {clauses}: {hit} expected score {score}")
        print(f"generation {gen}: {len(results)} searches")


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
