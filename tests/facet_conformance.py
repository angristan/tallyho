"""Optional Tantivy comparison for hierarchical facet queries and counts."""

import argparse
from collections import Counter
import json
import subprocess
import sys
import tempfile


# Tuples describe literal components. The same logical values go to both engines.
BATCHES = [
    ({
        "slash": [("a/b",), ("a/b", "c"), ("a/b", "c"), ("a/b", "c", "one")],
        "deep": [("a", "b", "c"), ("a/b", "c", "two"), ("a/b", "d")],
        "percent": [("a%2Fb", "c"), ("%", "%2F", "/")],
        "backslash": [("a\\b", "c"), ("a\\b", "c/d")],
        "unicode": [("café", "海/島"), ("café", "海/島", "été 2026")],
        "sibling": [("a/b!", "c"), ("a/b0", "c"), ("a", "bb")],
        "missing": [],
    }, []),
    ({
        "slash": [("a", "b"), ("a/b", "d")],
        "fresh": [("a/b", "c"), ("a/b", "c"), ("a\\b",), ("%", "100%")],
    }, ["deep", "sibling"]),
    None,  # Tallyho compaction compared with a new reference built from live rows.
]
ROOTS = {(), ("absent",)}
for batch in BATCHES:
    if batch:
        for values in batch[0].values():
            for value in values:
                ROOTS.update(value[:n] for n in range(1, len(value) + 1))
ROOTS = sorted(ROOTS)


def path(parts):
    return "/" + "/".join(s.replace("%", "%25").replace("/", "%2F") for s in parts)


def check(name, actual, expected):
    if actual != expected:
        raise ValueError(f"{name}: got {actual!r}, expected {expected!r}")


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("key", tokenizer_name="raw", stored=True)
    builder.add_facet_field("topic")
    schema = builder.build()

    def facet(parts):
        value = tv.Facet.from_encoded("\0".join(parts).encode())
        if parts:
            check("facet components", value.to_path(), list(parts))
        return value

    live = {}
    for gen, batch in enumerate(BATCHES, 1):
        if gen == 1 or batch is None:
            index = tv.Index(schema)
            writer = index.writer(num_threads=1)
        updates, deletes = batch or (live.copy(), [])
        if gen == 2:
            for key in [*updates, *deletes]:
                writer.delete_documents_by_term("key", key)
        for key in deletes:
            del live[key]
        live.update(updates)
        for key, values in updates.items():
            doc = tv.Document(key=key)
            for value in values:
                doc.add_facet("topic", facet(value))
            writer.add_document(doc)
        writer.commit()
        index.reload()
        searcher = index.searcher()
        matches = {}
        for root in ROOTS:
            query = tv.Query.term_query(schema, "topic", facet(root), "basic")
            found = searcher.search(query, limit=100)
            ids = sorted(searcher.doc(addr).get_first("key") for _, addr in found.hits)
            check("term total", found.count, len(ids))
            check(root, ids, sorted(k for k, values in live.items()
                                    if any(v[:len(root)] == root for v in values)))
            matches[path(root)] = ids
        buckets = searcher.aggregate(tv.Query.all_query(), {
            "paths": {"terms": {"field": "topic", "size": 100}},
        })["paths"]["buckets"]
        counts = {path(b["key"].split("\0")): b["doc_count"] for b in buckets}
        check("unique terms", len(counts), len(buckets))
        check("term counts", counts, dict(Counter(path(v) for vs in live.values() for v in set(vs))))
        yield matches, counts
        if gen >= 2:
            writer.wait_merging_threads()


def compare(th, root, snapshots):
    def cli(op, **data):
        p = subprocess.run([th, op, root], input=json.dumps(data), text=True, capture_output=True, timeout=20)
        if p.returncode:
            raise ValueError((op, data, p.stderr))
        return json.loads(p.stdout)

    schema = dict(fields=[dict(name="topic", kind="FacetEscaped", multiple=True)])
    for gen, (batch, (matches, counts)) in enumerate(zip(BATCHES, snapshots, strict=True), 1):
        if batch:
            updates, deletes = batch
            docs = [dict(id=k, source=json.dumps(dict(topic=[path(v) for v in vs])))
                    for k, vs in updates.items()]
            receipt = cli("import-json", schema=schema, documents=docs, deletes=deletes)
        else:
            receipt = cli("compact")
        check("generation", receipt, dict(generation=gen))
        check("verification", cli("verify")["generation"], gen)

        groups = []
        for parts in ROOTS:
            key = path(parts)
            expected = matches[key]
            query = cli("facet-filter", field="topic", path=key)
            parsed = cli("parse-index", text="topic:" + json.dumps(key, ensure_ascii=False) + "*",
                         options=dict(keyword_operators=True))
            for q in (query, parsed):
                page = cli("search", **dict(q, limit=100))
                check(key, page["total"], len(expected))
                check(key, sorted(hit["id"] for hit in page["hits"]), expected)
            # Python exposes no FacetCollector: count each immediate child's
            # matching IDs using its own Tantivy facet term query.
            children = [dict(path=path(v), count=len(matches[path(v)]))
                        for v in ROOTS if v and v[:-1] == parts and matches[path(v)]]
            children.sort(key=lambda c: (-c["count"], c["path"]))
            groups.append(dict(root=key, count=len(expected), children=children))
            level = dict(kind="facet", field="topic", prefix=key)
            buckets = cli("typed-aggregate", aggregation=dict(levels=[level]))
            check(key, [dict(path=b["path"][0], count=b["count"]) for b in buckets], children)
        req = dict(field="topic", roots=list(matches), size=0)
        check("collector", cli("collect-facets", facets=req, query=dict(limit=0)), groups)
        rows = cli("typed-aggregate", aggregation=dict(levels=[dict(kind="terms", field="topic")]))
        check("exact keys", len(rows), len(counts))
        check("exact counts", {b["path"][0]: b["count"] for b in rows}, counts)
        print(f"generation {gen}: {len(groups)} roots, {2 * len(groups)} searches, {len(rows)} exact paths")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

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
