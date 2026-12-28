"""Optional metric comparison. See docs/testing/aggregation-conformance.md#compare-metrics-with-tantivy."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


BATCHES = [
    ([("a", [-3, 2, 2], ["x", "y", "x"]), ("b", [2, 9], ["y"]), ("c", [], [])], []),
    ([("a", [-4, 9], ["z"])], []),
    ([("a", [-4], ["x"])], ["b"]),
]
SCHEMA = dict(fields=[dict(name="n", kind="I64", multiple=True),
                      dict(name="tag", kind="Keyword", multiple=True),
                      dict(name="j", kind="Json", indexed=False, fast=True, stored=False)])
SUFFIXES = ("", "_population", "_sampling")
MOMENTS = [base + s for base in ("variance", "std_deviation") for s in SUFFIXES]
BOUNDS = [side + s for side in ("upper", "lower") for s in SUFFIXES]


def cases():
    for prefix in ("", "j."):
        n, tag = prefix + "n", prefix + "tag"
        for label, opts in (("stats", {}), ("zero", dict(sigma=0)), ("half", dict(sigma=0.5)),
                            ("filled", dict(missing=7))):
            yield n.replace(".", "_") + "_" + label, n, "extended_stats", opts
        for field in (n, tag):
            for kind in ("value_count", "cardinality"):
                name = field.replace(".", "_") + "_" + kind
                yield name, field, kind, {}
                yield name + "_filled", field, kind, dict(missing=7 if field == n else "7")
        yield tag.replace(".", "_") + "_other", tag, "cardinality", dict(missing="other")
        yield n.replace(".", "_") + "_collision", n, "cardinality", dict(missing=2)


def reference(tv):
    if not tv.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tv.__version__)
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", tokenizer_name="raw", index_option="basic")
    builder.add_integer_field("n", fast=True, indexed=True)
    builder.add_text_field("tag", fast=True, tokenizer_name="raw")
    builder.add_json_field("j", fast=True, tokenizer_name="raw")
    index = tv.Index(builder.build())
    writer = index.writer(num_threads=1)
    aggs = {name: {kind: dict(field=field, **opts)} for name, field, kind, opts in cases()}
    for docs, deletes in BATCHES:
        for key in deletes:
            writer.delete_documents_by_term("id", key)
        for key, numbers, tags in docs:
            writer.delete_documents_by_term("id", key)
            doc = tv.Document(id=key)
            for value in numbers:
                doc.add_integer("n", value)
            for value in tags:
                doc.add_text("tag", value)
            doc.add_json("j", json.dumps(dict(n=numbers, tag=tags)))
            writer.add_document(doc)
        writer.commit()
        index.reload()
        yield index.searcher().aggregate(tv.Query.all_query(), aggs)
    writer.wait_merging_threads()


def typed(key, numbers, tags):
    fields = [dict(name="n", value=dict(I64=dict(value=v))) for v in numbers]
    fields.extend(dict(name="tag", value=dict(Keyword=dict(value=v))) for v in tags)
    obj = json.dumps(dict(n=numbers, tag=tags))
    fields.append(dict(name="j", value=dict(Json=dict(value=obj))))
    return dict(id=key, fields=fields)


def spec(name, field, kind, opts):
    leaf = field.split(".")[-1]
    if kind == "cardinality" and leaf == "n":
        kind = "numeric_cardinality"
    level = dict(kind=kind, tantivy_metrics=True, **opts)
    if "missing" in level:
        level["missing"] = str(level["missing"])
    if field.startswith("j."):
        level["json"] = dict(field="j", keys=[leaf], kind="I64" if leaf == "n" else "Text")
    else:
        level["field"] = field
    return dict(name=name, level=level)


def check(label, got, want, approx=False, nullable=False):
    if nullable and want is None and got is None:
        return
    if type(got) in (int, float) and type(want) in (int, float):
        if got == want or (approx and math.isclose(got, want, rel_tol=1e-12, abs_tol=1e-12)):
            return
    raise ValueError(f"{label}: got {got!r}, expected {want!r}")


def stats(name, row, ref):
    for k in ("count", "min", "max", "sum", "avg", "sum_of_squares"):
        check(f"{name}/{k}", row[k], ref[k], k in ("avg", "sum_of_squares"))
    bounds = ref["std_deviation_bounds"]
    for k in MOMENTS:
        check(f"{name}/{k}", row[k], ref[k], True, ref["count"] == 1)
    actual = row["std_deviation_bounds"]
    if ref["count"] == 1:
        check(f"{name}/bounds", actual, bounds, nullable=True)
        return
    if sorted(actual) != sorted(BOUNDS) or sorted(bounds) != sorted(BOUNDS):
        raise ValueError(f"{name}: unexpected bounds {actual}, {bounds}")
    for k in BOUNDS:
        check(f"{name}/{k}", actual[k], bounds[k], True)


def compare(gen, rows, results):
    paths = [(name, field.split(".")[0]) for name, field, _, _ in cases()]
    if sorted(tuple(r["path"]) for r in rows) != sorted(paths) or set(results) != {p[0] for p in paths}:
        raise ValueError(f"generation {gen}: unexpected or duplicate metric paths")
    for row in rows:
        name, _ = row["path"]
        label = f"{gen}/{name}"
        ref = results[name]
        if "value" not in ref:
            stats(label, row, ref)
            continue
        check(label, row["count"], ref["value"])


def load(data):
    result = json.loads(data)
    json.dumps(result, allow_nan=False)  # Reject NaN, infinities and overflow even in unused fields.
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    args = parser.parse_args()
    worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
    report = load(subprocess.check_output(worker))
    tree = dict(specs=[spec(*case) for case in cases()])
    with tempfile.TemporaryDirectory() as root:
        def cli(op, data):
            return load(subprocess.check_output([args.th, op, root], input=json.dumps(data), text=True))

        for gen, ((docs, deletes), results) in enumerate(zip(BATCHES, report.pop("snapshots"), strict=True), 1):
            batch = dict(schema=SCHEMA, documents=[typed(*doc) for doc in docs], deletes=deletes)
            check("generation", cli("commit-typed", batch)["generation"], gen)
            compare(gen, cli("aggregate-tree", dict(tree=tree)), results)
    print(json.dumps(dict(**report, checks=len(BATCHES) * len(tree["specs"]), failures=0)))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(dict(version=tantivy.__version__, snapshots=list(reference(tantivy))), allow_nan=False))
    else:
        main()
