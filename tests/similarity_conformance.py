"""Compare the two MoreLikeThis seed APIs. See docs/results/relevance.md."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


BATCHES = [
    ({"seed": {"body": "Café oak oak ash ash ash", "title": "Cedar grove"},
      "a": {"body": "café"}, "b": {"body": "oak"}, "c": {"body": "ash"},
      "d": {"body": "ash ash ash ash"}, "e": {"title": "Cedar grove"},
      "f": {"body": "other " * 64 + "oak", "title": "grove"},
      "g": {"body": "maple ash"}, "h": {"body": "cedar oak", "title": "ash"}}, []),
    ({"a": {"body": "oak maple", "title": "cedar"},
      "i": {"body": "oak café", "title": "pine"}}, ["d", "g"]),
    None,  # Rebuild from live documents for the compacted comparison.
]


def cases():
    for source in ("seed", "a", {"body": "absent oak oak café", "title": "cedar"},
                   {"body": ["ash ash", "oak ash"]}, {"body": ""}):
        for opts in ({}, {"min_tf": 2}, {"min_df": 3}, {"max_df": 2},
                     {"min_word_len": 5}, {"max_word_len": 3}, {"boost": 2.5},
                     {"exclude_terms": ["oak", "cedar"]}):
            yield source, dict({"min_df": 1, "min_tf": 1}, **opts)


def reference(tv):
    builder = tv.SchemaBuilder()
    # Do not store the ID: the indexed-seed API analyzes stored fields.
    builder.add_text_field("key", tokenizer_name="raw")
    for field in ("title", "body"):
        builder.add_text_field(field, stored=True)
    schema = builder.build()
    live = {}
    for generation, batch in enumerate(BATCHES, 1):
        if generation == 1 or batch is None:
            index = tv.Index(schema)
            writer = index.writer(num_threads=1)
        updates, deletes = batch or (live, [])
        if generation == 2:
            for key in [*updates, *deletes]:
                writer.delete_documents_by_term("key", key)
        for key in deletes:
            del live[key]
        live.update(updates)
        for key, fields in updates.items():
            writer.add_document(tv.Document(key=key, **fields))
        writer.commit()
        index.reload()
        searcher = index.searcher()
        addresses = {}
        ids = {}
        for key in live:
            query = tv.Query.term_query(schema, "key", key)
            ((_, addr),) = searcher.search(query, limit=10).hits
            addresses[key] = addr
            ids[addr.segment_ord, addr.doc] = key
        results = []
        for source, opt in cases():
            params = dict(min_doc_frequency=opt["min_df"], min_term_frequency=opt["min_tf"],
                          max_doc_frequency=opt.get("max_df"), max_query_terms=12,
                          min_word_length=opt.get("min_word_len"), max_word_length=opt.get("max_word_len"),
                          boost_factor=opt.get("boost", 1.0), stop_words=opt.get("exclude_terms", []))
            if isinstance(source, str):
                q = tv.Query.more_like_this_query(addresses[source], **params)
            else:
                q = tv.Query.more_like_this_document_fields_query(schema, source, **params)
            page = searcher.search(q, limit=10)
            hits = {ids[a.segment_ord, a.doc]: score for score, a in page.hits}
            if len(hits) != page.count:
                raise ValueError(f"incomplete reference page: {source}, {opt}")
            results.append(hits)
        yield results
        if generation >= 2:
            writer.wait_merging_threads()


def fields(doc):
    return [dict(name=name, value=value) for name, items in doc.items()
            for value in (items if isinstance(items, list) else [items])]


def compare(th, root, snapshots):
    def cli(op, request, *args):
        p = subprocess.run([th, op, root, *args], input=json.dumps(request), text=True,
                           capture_output=True, timeout=20)
        if p.returncode:
            raise ValueError(f"{op} {request}: {p.stderr}")
        return json.loads(p.stdout)

    for generation, (batch, results) in enumerate(zip(BATCHES, snapshots, strict=True), 1):
        if batch:
            updates, deletes = batch
            docs = [dict(id=k, text=fields(doc)) for k, doc in updates.items()]
            receipt = cli("commit", dict(documents=docs, deletes=deletes))
        else:
            receipt = cli("compact", {})
        if receipt["generation"] != generation:
            raise ValueError(receipt)
        largest_error = 0.0
        for (source, opt), expected in zip(cases(), results, strict=True):
            options = dict(opt, tantivy_mlt=True)
            if isinstance(source, str):
                page = cli("similar", options, source)
            else:
                page = cli("similar-text", dict(text=fields(source), options=options))
            hits = page["hits"]
            ids = [h["id"] for h in hits]
            if (page["total"] != len(expected) or page["generation"] != generation
                    or sorted(ids) != sorted(expected)):
                raise ValueError((generation, source, options, expected, page))
            last = math.inf
            for hit in hits:
                want = expected[hit["id"]]
                if hit["score"] > last or not math.isclose(hit["score"], want, rel_tol=2e-5, abs_tol=1e-6):
                    raise ValueError((generation, source, options, hit, want))
                last = hit["score"]
                largest_error = max(largest_error, abs(hit["score"] - want))
        print(f"generation {generation}: {len(results)} similarity pages, max score delta {largest_error:.3g}")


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
        pages = json.loads(subprocess.check_output(worker, timeout=60))
        with tempfile.TemporaryDirectory() as root:
            compare(args.th, root, pages)
