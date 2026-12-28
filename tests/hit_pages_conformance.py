"""Optional top_hits comparison. See docs/testing/aggregation-conformance.md#compare-top_hits-pages-with-tantivy."""

import argparse
import json
import subprocess
import sys
import tempfile


# ID, unique rank, repeated numbers, repeated keywords
BATCHES = [
    ([("c", 1, [8, -2, 8], ["z", "x", "z"]),
      ("a", 3, [4, 10], ["a"]),
      ("b", 2, [4], []),
      ("d", 5, [], ["d"])], []),
    ([("a", 6, [4, 12, 4], ["y", "x", "y"]),
      ("e", 4, [-5, 9], ["z"])], ["c"]),
]
KINDS = dict(tag="Keyword", n="I64", rank="I64")
CASES = {
    "all": ([{"rank": "desc"}], 0, 4),
    "middle": ([{"rank": "asc"}], 1, 2),
    "tail": ([{"rank": "desc"}], 3, 2),
    "zero": ([{"rank": "asc"}], 1, 0),
    "first-asc": ([{"n": "asc"}, {"rank": "desc"}], 0, 4),
    "first-desc": ([{"n": "desc"}, {"rank": "asc"}], 1, 2),
}


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(f"unexpected binding: {tv.__version__}")
    builder = tv.SchemaBuilder()
    for field in ("id", "tag"):
        builder.add_text_field(field, fast=True, tokenizer_name="raw", index_option="basic")
    for field in ("rank", "n"):
        builder.add_integer_field(field, fast=True, indexed=True)
    index = tv.Index(builder.build())
    writer = index.writer(heap_size=50_000_000, num_threads=1)
    for docs, deletes in BATCHES:
        for key in deletes:
            writer.delete_documents_by_term("id", key)
        for key, rank, numbers, tags in docs:
            writer.delete_documents_by_term("id", key)
            doc = tv.Document(id=key)
            doc.add_integer("rank", rank)
            for value in numbers:
                doc.add_integer("n", value)
            for value in tags:
                doc.add_text("tag", value)
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        pages = {}
        for name, (sort, offset, size) in CASES.items():
            options = {"sort": sort, "from": offset, "size": size, "docvalue_fields": ["id", *KINDS]}
            result = searcher.aggregate(tv.Query.all_query(), {"best": {"top_hits": options}})
            pages[name] = [hit["docvalue_fields"] for hit in result["best"]["hits"]]
        yield dict(segments=searcher.num_segments, count=searcher.num_docs, pages=pages)
    writer.wait_merging_threads()


def typed(docs, deletes):
    schema = dict(fields=[dict(name=f, kind=k, multiple=f != "rank") for f, k in KINDS.items()])
    documents = []
    for key, rank, numbers, tags in docs:
        fields = [dict(name=f, value={KINDS[f]: dict(value=v)})
                  for f, values in (("tag", tags), ("n", numbers), ("rank", [rank])) for v in values]
        documents.append(dict(id=key, fields=fields))
    return dict(schema=schema, documents=documents, deletes=deletes)


def request(sort, offset, size):
    keys = []
    for item in sort:
        (field, direction), = item.items()
        key = dict(field=field, ascending=direction == "asc")
        if field == "n":
            key.update(mode="first", missing_first=True)
        keys.append(key)
    best = dict(name="best", level=dict(kind="top_hits", size=size), hit_sort=keys,
                hit_offset=offset, docvalue_fields=list(KINDS), docvalue_occurrences=True)
    return dict(tree=dict(specs=[best]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    args = parser.parse_args()
    worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
    report = json.loads(subprocess.check_output(worker))
    snapshots = report.pop("snapshots")
    segments = [s["segments"] for s in snapshots]
    if segments != [1, 2]:
        raise ValueError(f"expected one then two Tantivy segments, got {segments}")
    errors = []
    with tempfile.TemporaryDirectory() as root:
        def cli(op, data):
            return json.loads(subprocess.check_output([args.th, op, root], input=json.dumps(data), text=True))

        for gen, (batch, snapshot) in enumerate(zip(BATCHES, snapshots, strict=True), 1):
            if cli("commit-typed", typed(*batch))["generation"] != gen:
                raise ValueError("unexpected generation")
            for name, case in CASES.items():
                row, = cli("aggregate-tree", request(*case))
                page = snapshot["pages"][name]
                expected = (snapshot["count"], [hit["id"] for hit in page],
                            [[dict(name=f, values=[{k: dict(value=v)} for v in hit[f]])
                              for f, k in KINDS.items()] for hit in page])
                actual = (row["count"], [[hit["id"]] for hit in row["hits"]], row["hit_fields"])
                if actual != expected:
                    errors.append(dict(generation=gen, case=name, actual=actual, expected=expected))
    print(json.dumps(dict(**report, segments=segments, checks=len(BATCHES) * len(CASES),
                          failures=len(errors), errors=errors), allow_nan=False))
    return int(bool(errors))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(dict(version=tantivy.__version__, snapshots=list(reference(tantivy))), allow_nan=False))
    else:
        sys.exit(main())
