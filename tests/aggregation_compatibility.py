"""Synthetic whole-key filters, term dictionaries and empty metrics. See docs/aggregation-compatibility.md."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


BATCHES = [
    [("a", ["ab", "abc", "cab"], [2]), ("b", ["ab", "blue"], [-3]), ("c", [], [])],
    [("d", ["abc", "amber", "éclair"], [5]), ("e", ["cab"], [])],
]
SCHEMA = dict(fields=[dict(name="n", kind="I64", multiple=True),
                      dict(name="tag", kind="Keyword", multiple=True),
                      dict(name="j", kind="Json", indexed=False, fast=True, stored=False)])
TERMS = [
    dict(include=["ab", "abc", "absent"], exclude=["ab"]),
    dict(include=[]),
    dict(exclude=[]),
    dict(include="ab"),
    dict(include="a.*", exclude=".*c"),
    dict(include=["éclair", "blue", "amber"], exclude="b.*"),
    dict(include="a.*", exclude=["abc"], missing="absent"),
    dict(exclude=["absent"], missing="absent"),
    dict(exclude=[], missing="absent"),
    dict(include=["ab", "absent"], missing="absent"),
    dict(min_doc_count=0),
    dict(min_doc_count=0, include="a.*", exclude=["ab"]),
    dict(min_doc_count=0, missing="absent"),
    dict(min_doc_count=1, include=["ab", "amber", "abc"]),
    dict(min_doc_count=2, include="a.*"),
]
METRICS = ["avg", "min", "max", "sum", "stats", "extended_stats", "value_count", "cardinality", "percentiles"]
RANKS = [5.0, 50.0, 95.0]


def cases():
    for prefix in ("", "j."):
        for i, opts in enumerate(TERMS):
            yield f"terms_{len(prefix)}_{i}", prefix + "tag", "terms", opts
        for kind in METRICS:
            yield f"{kind}_{len(prefix)}", prefix + "n", kind, {}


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
    for batch in BATCHES:
        for key, tags, numbers in batch:
            doc = tv.Document(id=key)
            for tag in tags:
                doc.add_text("tag", tag)
            for number in numbers:
                doc.add_integer("n", number)
            doc.add_json("j", json.dumps(dict(tag=tags, n=numbers)))
            writer.add_document(doc)
        writer.commit()
    writer.wait_merging_threads()
    index.reload()
    for key in (None, "a", "c", "none"):
        query = tv.Query.all_query() if key is None else tv.Query.term_query(index.schema, "id", key)
        aggs = {}
        for name, field, kind, opts in cases():
            if kind == "terms":
                opts = dict(opts, size=20, order={"_key": "asc"})
            elif key not in ("c", "none"):
                continue
            elif kind == "percentiles":
                opts = dict(percents=RANKS)
            aggs[name] = {kind: dict(field=field, **opts)}
        # Tallyho's exact metadata includes counts removed by the minimum.
        # Obtain those counts from the same untrimmed reference vocabulary.
        for name, spec_ in list(aggs.items()):
            if spec_.get("terms", {}).get("min_doc_count", 1) > 1:
                aggs[name + "_all"] = dict(terms=dict(spec_["terms"], min_doc_count=1))
        results = index.searcher().aggregate(query, aggs)
        for name in list(results):
            if name.endswith("_all"):
                full = results.pop(name)
                target = name.removesuffix("_all")
                minimum = aggs[target]["terms"]["min_doc_count"]
                removed = sum(b["doc_count"] for b in full["buckets"] if b["doc_count"] < minimum)
                results[target]["sum_other_doc_count"] += removed
        for name, result in results.items():
            if name.startswith("percentiles_"):
                values = [result["values"][str(rank)] for rank in RANKS]
                if not all(math.isnan(x) for x in values):
                    raise ValueError(f"{name}: expected undefined percentiles, got {values}")
                result["values"] = [None] * len(values)
        yield key, results


def typed(key, tags, numbers):
    fields = [dict(name="n", value=dict(I64=dict(value=v))) for v in numbers]
    fields.extend(dict(name="tag", value=dict(Keyword=dict(value=v))) for v in tags)
    obj = json.dumps(dict(n=numbers, tag=tags))
    fields.append(dict(name="j", value=dict(Json=dict(value=obj))))
    return dict(id=key, fields=fields)


def spec(name, field, kind, opts):
    leaf = field.split(".")[-1]
    level = dict(kind="numeric_cardinality" if kind == "cardinality" else kind, **opts)
    if kind == "terms":
        level.update(order="key_asc", size=20, terms_metadata=True, zero_terms=True)
    else:
        level.update(tantivy_metrics=True)
        if kind == "percentiles":
            level.update(percentiles=RANKS)
    if field.startswith("j."):
        level["json"] = dict(field="j", keys=[leaf], kind="Text" if leaf == "tag" else "I64")
    else:
        level["field"] = field
    return dict(name=name, level=level)


def compare(key, rows, results):
    errors = []
    expected = {name for name, _, kind, _ in cases() if kind == "terms" or key in ("c", "none")}
    if set(results) != expected:
        raise ValueError(f"{key}: incomplete reference")
    for name, field, kind, _ in cases():
        if name not in results:
            continue
        want = results[name]
        group = [r for r in rows if r["path"][0] == name]
        if kind == "terms":
            summary, *terms = group
            if summary["path"] != [name] or any(len(r["path"]) != 2 for r in terms):
                raise ValueError(f"{name}: bad terms paths")
            got = dict(buckets=[dict(key=r["path"][1], doc_count=r["count"]) for r in terms],
                       sum_other_doc_count=summary["sum_other_doc_count"])
            if summary["doc_count_error_upper_bound"] != 0:
                raise ValueError(f"{name}: expected exact counts")
            if "doc_count_error_upper_bound" in want:
                got["doc_count_error_upper_bound"] = 0
        else:
            row, = group
            if row["path"] != [name, field.split(".")[0]] or row["count"] != 0:
                raise ValueError(f"{name}: bad empty row {row}")
            if kind == "percentiles":
                got = dict(values=row["percentiles"])
            elif "value" in want:
                got = dict(value=row["count" if kind in ("value_count", "cardinality") else kind])
            else:
                got = {k: row[k] for k in want}
        if got != want:
            errors.append(f"{key}/{name}: got {got}, expected {want}")
    if {r["path"][0] for r in rows} != set(results):
        raise ValueError("unexpected names")
    return errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    args = parser.parse_args()
    worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
    report = json.loads(subprocess.check_output(worker))
    checks = 0
    errors = []
    with tempfile.TemporaryDirectory() as root:
        def cli(op, data):
            result = json.loads(subprocess.check_output([args.th, op, root], input=json.dumps(data), text=True))
            json.dumps(result, allow_nan=False)
            return result

        for batch in BATCHES:
            cli("commit-typed", dict(schema=SCHEMA, documents=[typed(*doc) for doc in batch]))
        for key, results in report.pop("snapshots"):
            query = {} if key is None else dict(allowed_ids=[key])
            specs = [spec(*case) for case in cases() if case[0] in results]
            rows = cli("aggregate-tree", dict(query=query, tree=dict(specs=specs)))
            errors.extend(compare(key, rows, results))
            checks += len(results)
    if errors:
        raise ValueError("\n".join(errors))
    print(json.dumps(dict(**report, checks=checks, failures=0)))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy

        print(json.dumps(dict(version=tantivy.__version__, snapshots=list(reference(tantivy))), allow_nan=False))
    else:
        main()
