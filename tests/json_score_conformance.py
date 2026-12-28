"""Optional synthetic differential test. See docs/testing/json-conformance.md#compare-json-string-scores-with-tantivy."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


SCHEMA = dict(retain_source=True, fields=[dict(name="meta", kind="Json", multiple=True)])
BATCHES = [
    (dict(single=[dict(a="Red")],
          long=[dict(a="red blue green", b="red red red")],
          array=[dict(a=["red", "red blue", "RED"])],
          other=[dict(b="red", items=[dict(a="red"), dict(a="red")])],
          empty=[{}, dict(a=[], b=None)],
          missing=[],
          gone=[dict(a="red red", b="blue blue blue blue")]), []),
    (dict(repeated=[dict(a="red"), dict(a="red red", b="red")],
          mixed=[dict(a=["red", 5, True], items=[dict(a="red blue")])],
          scalars=[dict(n=[1, -3, 1.5], ok=False)],
          split=[dict(p=["red", "blue", "red", "blue"])],
          roots=[dict(p="red"), dict(p="blue")],
          objects=[dict(items=[dict(p="red"), dict(p="blue")])],
          within=[dict(p="red x blue")],
          spacer=[dict(p=["red", "", "blue"])],
          scalar=[dict(p=["red", 1, None, False, "blue"])],
          empty=[dict(a="")]), []),
    ({}, ["gone", "scalars"]),
    None,  # Compact.
]

# Path, text, and hand-counted frequencies before masking deletions.
TERMS = [
    (["a"], "red", dict(single=1, long=1, array=3, gone=2, repeated=3, mixed=1)),
    (["b"], "red", dict(long=3, other=1, repeated=1)),
    (["items", "a"], "red", dict(other=2, mixed=1)),
    (["a"], "blue", dict(long=1, array=1)),
    (["b"], "blue", dict(gone=4)),
    (["a"], "absent", {}),
]
PHRASES = [
    (["a"], "red blue", dict(long=1, array=1)),
    (["a"], "blue red", {}),  # Would match across array elements.
    (["a"], "red red", dict(gone=1, repeated=1)),
    (["b"], "red red", dict(long=2)),
    (["b"], "blue blue", dict(gone=3)),
    (["items", "a"], "red blue", dict(mixed=1)),
    (["items", "a"], "red red", {}),  # Separate objects in other.
    (["a"], "red blue green", dict(long=1)),
]
# Drop a long token in the Tantivy parser to get nonadjacent offsets.
# Use the surviving words and explicit offsets for Tallyho.
GAPPED = [
    (["a"], "red red", dict(array=1, repeated=1), 2),
    (["items", "a"], "red red", dict(other=1), 2),
    (["p"], "red blue", dict(split=2, roots=1, within=1, scalar=1), 2),
    (["items", "p"], "red blue", dict(objects=1), 2),
    (["p"], "red blue", dict(spacer=1), 3),
    (["p"], "red blue", dict(split=1), 6),
]
CASES = [(*case, 1) for case in TERMS + PHRASES] + GAPPED
WORD_DOCS = {(tuple(keys), word): set(freqs) for keys, word, freqs in TERMS}
WORD_DOCS.update({(("items", "a"), "blue"): {"mixed"}, (("a",), "green"): {"long"}})


for word in ("red", "blue"):
    WORD_DOCS[("p",), word] = {"split", "roots", "within", "spacer", "scalar"}
    WORD_DOCS[("items", "p"), word] = {"objects"}


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def score_check(label, actual, expected):
    if not math.isclose(actual, expected, rel_tol=2e-5, abs_tol=1e-6):
        raise ValueError(f"{label}: score {actual}, expected {expected}")


def reference(tv):
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    builder.add_json_field("meta")
    schema = builder.build()
    live = {}
    for gen, batch in enumerate(BATCHES, 1):
        if gen == 1 or batch is None:
            index = tv.Index(schema)
            writer = index.writer(num_threads=1)
            indexed = set()
        rows, deletes = batch or (live, [])
        if batch:
            for key in [*deletes, *rows.keys() & live.keys()]:
                writer.delete_documents_by_term("id", key)
            for key in deletes:
                del live[key]
            live.update(rows)
        for key, values in rows.items():
            doc = tv.Document(id=key)
            for value in values:
                doc.add_json("meta", json.dumps(value))
            writer.add_document(doc)
        indexed.update(rows)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        check((gen, "live"), searcher.num_docs, len(live))
        check((gen, "segments"), searcher.num_segments, (1, 2, 2, 1)[gen - 1])

        # Tokens per nonempty row: 1+6+4+3+6, then 4+5+4 and 4+2+2+3+2+4.
        n = (7, 17, 17, 14)[gen - 1]
        avgdl = (20, 50, 50, 40)[gen - 1] / n
        snapshot = []
        for keys, text, frequencies, distance in CASES:
            value = f'"{text}"' if " " in text else text
            if distance > 1:
                left, right = text.split()
                value = '"' + " ".join([left, *(["x" * 50] * (distance - 1)), right]) + '"'
            query = ".".join(["meta", *keys]) + ":" + value
            page = searcher.search(index.parse_query(query), limit=100)
            hits = {searcher.doc(addr).get_first("id"): score for score, addr in page.hits}
            check((gen, query, "total"), page.count, len(hits))
            check((gen, query), set(hits), live.keys() & frequencies.keys())
            idf = 0.0
            for word in text.split():
                df = len(indexed & WORD_DOCS[tuple(keys), word])
                idf += math.log1p((n - df + 0.5) / (df + 0.5))
            for key, score in hits.items():
                tf = frequencies[key]
                expected = idf * 2.2 * tf / (tf + 1.2 * (0.25 + 0.75 / avgdl))
                score_check(("Tantivy", gen, query, key), score, expected)
            snapshot.append(hits)
        yield snapshot
        if gen in (3, 4):
            writer.wait_merging_threads()


def document(key, values):
    fields = [dict(name="meta", value=dict(Json=dict(value=json.dumps(v)))) for v in values]
    return dict(id=key, stored="", fields=fields)


def run(th, root, snapshots):
    def cli(op, data=None, *args):
        proc = subprocess.run([th, op, root, *args], input=json.dumps(data) if data else "",
                              text=True, capture_output=True)
        if proc.returncode:
            raise ValueError(f"{gen} {op} {args} {data}: {proc.stderr}")
        return json.loads(proc.stdout)

    for gen, (batch, snapshot) in enumerate(zip(BATCHES, snapshots, strict=True), 1):
        if batch:
            rows, deletes = batch
            docs = [document(k, values) for k, values in rows.items()]
            result = cli("commit-typed", dict(schema=SCHEMA, documents=docs, deletes=deletes))
        else:
            result = cli("compact")
        check("generation", result, dict(generation=gen))
        for (keys, text, _, distance), expected in zip(CASES, snapshot, strict=True):
            predicate = dict(keys=keys, text=text)
            kinds = ("Text", "ScoredPhrase") if " " in text else ("Term", "ScoredTerm")
            for kind in kinds:
                clause = dict(kind="json", field="meta", json={kind: predicate})
                if distance > 1:
                    clause.update(positions=[0, distance], tantivy_json_positions=True)
                query = dict(limit=100, tantivy_stats=True, clauses=[clause])
                page = cli("search", query)
                label = (gen, keys, text, distance, kind)
                check(label, page["generation"], gen)
                check(label, page["total"], len(expected))
                hits = page["hits"]
                check(label, sorted(h["id"] for h in hits), sorted(expected))
                if kind in ("Term", "Text"):
                    check(label, [h["score"] for h in hits], [1.0] * len(expected))
                    continue
                # Tantivy and th can break equal-score ties differently.
                check((label, "order"), [expected[h["id"]] for h in hits], list(expected.values()))
                for hit in hits:
                    key = hit["id"]
                    score_check((label, key), hit["score"], expected[key])
                    if kind == "ScoredPhrase" or key in ("single", "array", "repeated", "other"):
                        details = cli("explain", query, key)
                        check((label, key), (details["id"], details["generation"], details["matched"]),
                              (key, gen, True))
                        check((label, key, "explain"), details["score"], hit["score"])
        print(f"generation {gen}: {len(snapshot)} query pairs, {sum(map(len, snapshot))} scores")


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
