"""Optional synthetic differential test. See docs/testing/conformance.md#compare-repeated-text-fields-with-tantivy."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


FIELDS = ("body", "title")
SCHEMA = dict(retain_source=True, fields=[dict(name=f, kind="Text", multiple=True) for f in FIELDS])
MODES = dict(simple={}, stop=dict(tokenizer=dict(kind="simple", stopwords=["the"])),
             raw=dict(tokenizer=dict(kind="raw", lowercase=False)))


def batches(mode):
    rows = dict(joined=["a b"], split=["a", "b"], twice=["a", "b", "a", "b"],
                repeat=["a", "a"], inner=["a the b"], longer=["a x b"],
                middle=["a", "the the", "b"], trailing=["a the the", "b"],
                leading=["a", "the the b"], gone=["b", "a"], missing=[])
    rows.update(empty=[""], gap=["a", "", "b"], gaps=["a", "", "", "b"],
                edges=["", "a", "b", ""], filtered=["the", "the"])
    docs = {key: [("body", v) for v in values] for key, values in rows.items()}
    docs["mixed"] = [("body", "a"), ("title", "b"), ("body", "b"), ("title", "a")]
    docs["title"] = [("title", "a"), ("title", "b")]
    docs["across"] = [("title", "a"), ("body", "b")]
    yield docs, []
    yield dict(split=[("body", "a b")], twice=[], missing=[("body", "a"), ("body", "a")]), ["gone"]
    yield None  # Compact.


def document(key, fields):
    return dict(id=key, stored="", fields=[dict(name=f, value=dict(Text=dict(value=v)))
                                          for f, v in fields])


def positions(mode, fields):
    cursor = dict.fromkeys(FIELDS, 0)
    result = {}
    for field, value in fields:
        base = cursor[field]
        for offset, word in enumerate([value] if mode == "raw" else value.split()):
            if mode == "stop" and word == "the":
                continue
            result.setdefault((field, word), []).append(base + offset)
            cursor[field] = base + offset + 1
        cursor[field] += 1
    return result


def cases(tv, schema, mode, live):
    vectors = [positions(mode, row) for row in live.values()]
    for field in FIELDS:
        for word in ["a", "b", "the"] + (["a b", ""] if mode == "raw" else []):
            yield dict(field=field, kind="raw_term", text=word), tv.Query.term_query(schema, field, word)
        if mode == "raw":
            for words in [("a", ""), ("", "b"), ("", ""), ("a", "", "b")]:
                offsets = list(range(0, 2 * len(words), 2))
                yield (dict(field=field, kind="raw_phrase", terms=words, positions=offsets),
                       tv.Query.phrase_query(schema, field, list(zip(offsets, words))))
        gaps = {b - a for vec in vectors for a in vec.get((field, "a"), [])
                for b in vec.get((field, "b"), []) if b > a}
        exact = [(d, 0) for d in sorted(gaps | {1, 2, 3, 4})]
        for gap, slop in exact + [(1, 1), (1, 2), (1, 3), (2, 1)]:
            clause = dict(field=field, kind="raw_phrase", terms=["a", "b"], positions=[0, gap],
                          slop=slop, tantivy_slop=slop > 0)
            yield clause, tv.Query.phrase_query(schema, field, [(0, "a"), (gap, "b")], slop)


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def reference(tv, mode):
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    for field in FIELDS:
        builder.add_text_field(field, stored=True, tokenizer_name="default" if mode == "simple" else mode)
    schema = builder.build()
    live = {}
    for gen, batch in enumerate(batches(mode), 1):
        if gen == 1 or batch is None:
            index = tv.Index(schema)
            if mode == "stop":
                analyzer = tv.TextAnalyzerBuilder(tv.Tokenizer.simple())
                index.register_tokenizer(mode, analyzer.filter(tv.Filter.custom_stopword(["the"])).build())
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
            for field, value in fields:
                doc.add_text(field, value)
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()

        def hits(query):
            page = searcher.search(query, limit=100)
            rows = [(searcher.doc(addr), score) for score, addr in page.hits]
            check("Tantivy count", len({doc.get_first("id") for doc, _ in rows}), page.count)
            return rows

        stored = {doc.get_first("id"): doc for doc, _ in hits(tv.Query.all_query())}
        check("Tantivy live", stored.keys(), live.keys())
        for key, doc in stored.items():
            for field in FIELDS:
                check((key, field), doc.get_all(field), [v for f, v in live[key] if f == field])
        yield [(clause, {doc.get_first("id"): score for doc, score in hits(query)})
               for clause, query in cases(tv, schema, mode, live)]
        if gen >= 2:
            writer.wait_merging_threads()


def run(th, root, mode, snapshots):
    def cli(op, data=None, *args):
        cmd = [th, op, root, *args]
        proc = subprocess.run(cmd, input=json.dumps(data) if data else "", text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{label} {cmd} {data}: {proc.stderr}")
        if op == "postings":
            return sorted(map(json.loads, proc.stdout.splitlines()), key=lambda r: r["id"])
        return json.loads(proc.stdout)

    live = {}
    for gen, (batch, results) in enumerate(zip(batches(mode), snapshots, strict=True), 1):
        label = f"{mode}/{gen}"
        if batch:
            updates, deletes = batch
            for key in deletes:
                del live[key]
            live.update(updates)
            docs = [document(k, row) for k, row in updates.items()]
            data = dict(schema=SCHEMA, analyzer=MODES[mode], deletes=deletes, documents=docs)
            result = cli("commit-typed", data)
        else:
            result = cli("compact")
        check(label, result, dict(generation=gen))
        page = cli("search", dict(limit=100))
        check(label, sorted(h["id"] for h in page["hits"]), sorted(live))
        postings = {}
        for key, row in live.items():
            check((label, key), cli("get-typed", None, key), document(key, row))
            terms = []
            for (field, word), pos in sorted(positions(mode, row).items()):
                info = dict(frequency=len(pos), positions=pos)
                terms.append(dict(field=field, term=word, **info))
                postings.setdefault((field, word), []).append(dict(id=key, **info))
            vector = cli("term-vector", dict(id=key, fields=FIELDS))
            check((label, key, "vector"), vector["terms"], terms)
            check((label, key, "tokens"), vector["tokens"], sum(t["frequency"] for t in terms))
        for (field, word), expected in postings.items():
            rows = cli("postings", dict(field=field, term=word))
            check((label, field, word), rows, sorted(expected, key=lambda r: r["id"]))
        for field in FIELDS:
            dictionary = [dict(term=w, documents=len(rows), occurrences=sum(r["frequency"] for r in rows))
                          for (f, w), rows in sorted(postings.items()) if f == field]
            check((label, field, "terms"), cli("terms", dict(field=field)), dictionary)
            if dictionary:
                tail = cli("terms", dict(field=field, after=dictionary[0]["term"]))
                check((label, field, "after"), tail, dictionary[1:])
        check((label, "verify"), cli("verify")["documents"], len(live))
        for clause, expected in results:
            page = cli("search", dict(limit=100, clauses=[clause], tantivy_stats=True, tantivy_norms=True))
            check(label, page["generation"], gen)
            check((label, clause), page["total"], len(expected))
            check((label, clause), sorted(h["id"] for h in page["hits"]), sorted(expected))
            for hit in page["hits"]:
                score = expected[hit["id"]]
                if not math.isclose(hit["score"], score, rel_tol=2e-5, abs_tol=1e-6):
                    raise ValueError(f"{label} {clause}: {hit} expected score {score}")
        print(f"{label}: {len(live)} documents, {len(results)} searches")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        if not tantivy.__version__.startswith("tantivy v0.26.2,"):
            raise ValueError(tantivy.__version__)
        print(json.dumps({m: list(reference(tantivy, m)) for m in MODES}, allow_nan=False))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("th")
        parser.add_argument("--binding", required=True, help="trusted site-packages directory")
        args = parser.parse_args()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
        for mode, snapshots in json.loads(subprocess.check_output(worker)).items():
            with tempfile.TemporaryDirectory() as root:
                run(args.th, root, mode, snapshots)
