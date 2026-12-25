"""Optional: python3 -ISB tests/regex_slop_conformance.py ./th --binding "$TANTIVY_PATH"."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


def corpora():
    # Separate segments would change the merge order. Each fixture gets one writer commit.
    for extra in ("a aa b", "aa", "bb"):
        yield [["a a b b"], [extra]]
    yield [["b a c b c a"]]
    yield [[s] for s in ("a", "a a", "a b", "b a", "a x b", "a aa b bb",
                         "aa bb c", "c b aa", "a c b", "a a b b", "bb aa c a b c",
                         "a a b c b a", "b a c b c a", "a b c a b c", "aa", "x")] + [
        ["a", "b"], ["aa", "", "bb"], ["b", "a"], ["b a", "a b"]]


def cases():
    for terms in (["a.*", "b.*"], ["a", "b.*"], ["a.*", "a.*"], [".*", "b.*"],
                  ["a.*", "b.*", "c"], ["a|aa", "b", "a.*"], ["a.*", "missing"]):
        for slop in (1, 2, 3):
            yield terms, [], slop
    for slop in (1, 2):
        yield ["a.*", "b.*"], [0, 2], slop
        yield ["a.*", "b.*", "c"], [0, 2, 3], slop


def reference(tv, rows):
    schema = (tv.SchemaBuilder().add_text_field("id", stored=True, tokenizer_name="raw")
              .add_text_field("body").build())
    index = tv.Index(schema)
    writer = index.writer(num_threads=1)
    for i, values in enumerate(rows):
        doc = tv.Document(id=str(i))
        for value in values:
            doc.add_text("body", value)
        writer.add_document(doc)
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()
    results = []
    for terms, positions, slop in cases():
        words = list(zip(positions, terms)) if positions else terms
        q = tv.Query.regex_phrase_query(schema, "body", words, slop)
        page = searcher.search(q, limit=len(rows))
        expected = {}
        for score, addr in page.hits:
            detail = json.loads(q.explain(searcher, addr).to_json())
            freq = detail["details"][0]["details"][2]["details"][0]
            if not freq["description"].startswith("freq,"):
                raise ValueError(freq)
            expected[searcher.doc(addr).get_first("id")] = [score, freq["value"]]
        if len(expected) != page.count:
            raise ValueError("incomplete reference results")
        results.append(expected)
    return results


def compare(th, root, rows, results):
    def cli(op, data):
        proc = subprocess.run([th, op, root], input=json.dumps(data), text=True,
                              capture_output=True, timeout=10)
        if proc.returncode:
            raise ValueError(f"{op}: {proc.stderr}")
        return json.loads(proc.stdout)

    schema = dict(fields=[dict(name="body", kind="Text", multiple=True)])
    docs = [dict(id=str(i), fields=[dict(name="body", value=dict(Text=dict(value=v)))
                                    for v in values]) for i, values in enumerate(rows)]
    cli("commit-typed", dict(schema=schema, documents=docs))
    lengths = [sum(len(v.split()) for v in values) for values in rows]
    avg = sum(lengths) / len(rows)
    checked = 0
    for (terms, positions, slop), expected in zip(cases(), results, strict=True):
        clause = dict(kind="regex_phrase", field="body", terms=terms, positions=positions,
                      slop=slop, tantivy_slop=True)
        page = cli("search", dict(clauses=[clause], limit=len(rows), tantivy_regex_phrase=True,
                                  tantivy_stats=True, tantivy_norms=True))
        actual = {h["id"]: h["score"] for h in page["hits"]}
        if page["total"] != len(expected) or actual.keys() != expected.keys():
            raise ValueError((clause, rows, actual, expected))
        # All lengths fit the exact part of the norm table. Invert BM25 to
        # compare the engine frequency to the binding's explanation directly.
        idf = 0
        for term in terms:
            df = sum(term in " ".join(values).split() for values in rows)
            idf += math.log((len(rows) + 1) / (df + 0.5))
        for key, (score, freq) in expected.items():
            value = actual[key]
            tf = value * 1.2 * (0.25 + 0.75 * lengths[int(key)] / avg) / (2.2 * idf - value)
            if not (math.isclose(value, score, rel_tol=2e-5, abs_tol=1e-6)
                    and math.isclose(tf, freq, abs_tol=1e-6)):
                raise ValueError((clause, rows, key, value, score, tf, freq))
            checked += 1
    return checked


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        if not tantivy.__version__.startswith("tantivy v0.26.2,"):
            raise ValueError(tantivy.__version__)
        print(json.dumps([reference(tantivy, rows) for rows in corpora()], allow_nan=False))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("th")
        parser.add_argument("--binding", required=True)
        args = parser.parse_args()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
        snapshots = json.loads(subprocess.check_output(worker))
        checked = 0
        for rows, results in zip(corpora(), snapshots, strict=True):
            with tempfile.TemporaryDirectory() as root:
                checked += compare(args.th, root, rows, results)
        print(f"{sum(map(len, snapshots))} queries, {checked} scores and frequencies")
