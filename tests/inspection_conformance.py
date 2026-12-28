"""Optional dictionary and numeric batch comparison. See docs/results/inspect.md#compatibility-with-tantivy-py-0262."""

import argparse
from collections import Counter
import json
import subprocess
import sys
import tempfile


TYPES = dict(n=("I64", "integer"), u=("U64", "unsigned"),
             f=("F64", "float"), ok=("Bool", "boolean"))
SCHEMA = dict(fields=[dict(name="body", kind="Text")] + [
    dict(name=k, kind=kind, multiple=True, fast=True, stored=False)
    for k, (kind, _) in TYPES.items()])
BATCHES = [
    ({"a": dict(body="red cab cat car car", n=[-2**63, 1], ok=[True, False]),
      "b": dict(body="blue car cat cat", f=[-3.5, 1.5]),
      "c": dict(body="red café car cart", u=[2**64 - 1, 0], n=[4, -5], ok=[False, True]),
      "d": dict(body="blue car cary"), "empty": {}}, []),
    ({"b": dict(body="red cat cary cary", n=[7, 0], f=[0.0, -0.75], ok=[False]),
      "e": dict(body="red car cat", u=[0, 9], n=[2**63 - 1])}, ["a"]),
    None,  # Compare compaction with a fresh reference containing only live rows.
]


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: got {actual!r}, expected {expected!r}")


def reference(tv):
    builder = tv.SchemaBuilder()
    builder.add_text_field("key", tokenizer_name="raw", stored=True)
    builder.add_text_field("body")
    for k, (_, kind) in TYPES.items():
        getattr(builder, f"add_{kind}_field")(k, indexed=True, fast=True)
    schema = builder.build()
    live = {}
    for generation, batch in enumerate(BATCHES, 1):
        if generation == 1 or batch is None:
            physical_docs = Counter()
            physical_counts = Counter()
            index = tv.Index(schema)
            writer = index.writer(num_threads=1)
        updates, deletes = batch or (live.copy(), [])
        if generation == 2:
            for key in [*updates, *deletes]:
                writer.delete_documents_by_term("key", key)
        for key in deletes:
            del live[key]
        live.update(updates)
        for key, fields in updates.items():
            doc = tv.Document(key=key)
            if "body" in fields:
                doc.add_text("body", fields["body"])
                tokens = fields["body"].split()
                physical_docs.update(set(tokens))
                physical_counts.update(tokens)
            for name, (_, kind) in TYPES.items():
                for v in fields.get(name, []):
                    getattr(doc, f"add_{kind}")(name, v)
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        all_docs = tv.Query.all_query()
        page = searcher.search(all_docs, limit=100)
        addresses = {searcher.doc(a).get_first("key"): a for _, a in page.hits}
        check("unique IDs", len(addresses), page.count)
        check("live IDs", sorted(addresses), sorted(live))
        terms, lexical, numbers = [], [], []
        prefixes = ("", "ca", "caf", "car", "café", "CA", "missing")
        for prefix in prefixes:
            dictionary = searcher.terms_with_prefix("body", prefix)
            check("physical document counts", dict(dictionary),
                  {t: n for t, n in physical_docs.items() if t.startswith(prefix)})
            ordered = sorted(dictionary)
            for limit in (1, 2, 3, 100):
                request = dict(field="body", prefix=prefix, limit=limit, physical=True)
                ranked = searcher.terms_with_prefix("body", prefix, None, limit)
                terms.append((request, [dict(term=t, documents=df, occurrences=physical_counts[t])
                                        for t, df in ranked]))
                lexical.append((request, [dict(term=t, documents=df, occurrences=physical_counts[t])
                                          for t, df in ordered[:limit]]))
        for word in (None, "red", "blue", "absent"):
            # An explicit all-query forces live posting counts after deletions.
            query = tv.Query.term_query(schema, "body", word) if word else all_docs
            counts = Counter()
            for doc in live.values():
                tokens = doc.get("body", "").split()
                if not word or word in tokens:
                    counts.update(tokens)
            for prefix in prefixes:
                for limit in (1, 2, 3, 100):
                    result = searcher.terms_with_prefix("body", prefix, query, limit)
                    expected = [dict(term=t, documents=df, occurrences=counts[t]) for t, df in result]
                    request = dict(field="body", prefix=prefix, limit=limit)
                    if word:
                        request["filter"] = dict(clauses=[dict(field="body", text=word)], offset=10, limit=0)
                    terms.append((request, expected))
                    # Even an explicit match-all filter overrides physical mode.
                    terms.append((dict(request, physical=True, filter=request.get("filter", {})), expected))
        for field in TYPES:
            for ids in ([], ["empty"], sorted(live, reverse=True) + ["c", "empty", "c"]):
                values = searcher.fast_field_values(field, [addresses[k] for k in ids])
                check(field, values, [live[k].get(field, [None])[0] for k in ids])
                numbers.append((dict(field=field, ids=ids), [
                    None if v is None else {TYPES[field][0]: dict(value=v)} for v in values]))
        yield terms, lexical, numbers
        if generation >= 2:
            writer.wait_merging_threads()


def document(key, fields):
    values = []
    if "body" in fields:
        values.append(dict(name="body", value=dict(Text=dict(value=fields["body"]))))
    for field, (kind, _) in TYPES.items():
        for v in fields.get(field, []):
            values.append(dict(name=field, value={kind: dict(value=v)}))
    return dict(id=key, fields=values)


def compare(th, root, snapshots):
    def cli(op, request, error=None):
        p = subprocess.run([th, op, root], input=json.dumps(request), text=True, capture_output=True, timeout=20)
        if error is not None:
            if p.returncode != 1 or error not in p.stderr or p.stdout:
                raise ValueError((op, request, p.returncode, p.stderr))
            return
        if p.returncode:
            raise ValueError((op, request, p.stderr))
        return json.loads(p.stdout)

    for generation, (batch, (terms, lexical, numbers)) in enumerate(zip(BATCHES, snapshots, strict=True), 1):
        if batch:
            updates, deletes = batch
            docs = [document(k, row) for k, row in updates.items()]
            receipt = cli("commit-typed", dict(schema=SCHEMA, documents=docs, deletes=deletes))
        else:
            receipt = cli("compact", {})
        check("generation", receipt, dict(generation=generation))
        for request, expected in terms:
            check((generation, request), cli("terms-with-prefix", request), expected)
        for request, expected in lexical:
            check((generation, request), cli("terms", request), expected)
        for request, expected in numbers:
            check((generation, request), cli("fast-field-values", request), expected)
        cli("fast-field-values", dict(field="unknown", ids=[]), "invalid arguments")
        bad = "a" if generation > 1 else "absent"
        cli("fast-field-values", dict(field="n", ids=["b", bad]), "document not found")
        print(f"generation {generation}: {len(terms)} ranked prefixes, {len(lexical)} lexical pages, {len(numbers)} numeric batches")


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
        snapshots = json.loads(subprocess.check_output(worker, timeout=60))
        with tempfile.TemporaryDirectory() as root:
            compare(args.th, root, snapshots)
