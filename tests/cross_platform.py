"""Optional: python3 -ISB tests/cross_platform.py ./th ./arm-wrapper
Or: python3 -ISB tests/cross_platform.py ./th ./th-arm64 --emulator qemu-aarch64
Both commands must see the same temporary directory.
"""

import argparse
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def cli(*command):
    def run(*args, reject=False, **request):
        result = subprocess.run([*command, *args], input=json.dumps(request, ensure_ascii=False),
                                capture_output=True, encoding="utf-8", timeout=120)
        if reject:
            assert result.returncode == 1 and not result.stdout and result.stderr.startswith("th:"), result
            return result.stderr
        assert result.returncode == 0 and not result.stderr, result
        return json.loads(result.stdout)
    return run


def compare(left, right):
    if isinstance(left, dict):
        assert left.keys() == right.keys(), (left, right)
        for key in left:
            compare(left[key], right[key])
    elif isinstance(left, list):
        assert len(left) == len(right), (left, right)
        for a, b in zip(left, right):
            compare(a, b)
    elif isinstance(left, float) or isinstance(right, float):
        assert math.isclose(left, right, rel_tol=1e-7, abs_tol=1e-10), (left, right)
    else:
        assert left == right, (left, right)


def page(writer, reader, *args, **request):
    result = reader(*args, **request)
    compare(writer(*args, **request), result)
    return result


def ids(result):
    return [hit["id"] for hit in result["hits"]]


def flat(writer, reader, index):
    def doc(key, text):
        return dict(id=key, text=[dict(name="body", value=text)])

    segments = [("a", 4100), ("z", 8193)]
    total = sum(count for _, count in segments)
    special = []
    for generation, (prefix, count) in enumerate(segments, 1):
        docs = []
        for i in range(count):
            key = f"{prefix}{i + int(prefix == 'z' and i >= 4096):05d}"
            text = "blue green token" + str(i % 97)
            if i in (0, 4095, 4096, count - 1):
                special.append(key)
                text = "blue café 海 🌏"
            elif i % 200 == 0:
                text = "blue blue green"
            docs.append(doc(key, text))
        assert writer("commit", index, documents=docs)["generation"] == generation
        # Both flat segments have impacts; only the second has a paged directory.
        with (index / f"seg-{generation}.th").open("rb") as f:
            header = f.read(42)
        wire = int.from_bytes(header[4:8], "little")
        assert wire & 0x09000000 == 0x09000000
        assert bool(wire & 0x02000000) == (prefix == "z")
        assert int.from_bytes(header[40:42], "little") >> 9 == (5 if prefix == "a" else 0)

    assert reader("verify", index)["documents"] == total
    reader("get", index, "z04096", reject=True)
    clauses = [dict(field="body", text="blue")]
    broad = page(writer, reader, "search", index, clauses=clauses, limit=32)
    assert broad["total"] == total and broad["hits"][0]["score"] > 0
    # One more hit forces the ordinary postings path.
    full = page(writer, reader, "search", index, clauses=clauses, limit=33)
    assert full["total"] == total and len(full["hits"]) == 33
    compare(broad["hits"], full["hits"][:32])
    rare = dict(clauses=[dict(field="body", text="café")])
    assert ids(page(writer, reader, "search", index, **rare)) == special
    for key in special:
        assert reader("get", index, key)["text"][0]["value"] == "blue café 海 🌏"

    removed, changed = special[2], special[6]
    reader("commit", index, deletes=[removed], documents=[doc(changed, "plum")])
    for generation in (3, 4):
        stats = writer("verify", index)
        assert (stats["generation"], stats["documents"]) == (generation, total - 1)
        writer("get", index, removed, reject=True)
        assert writer("get", index, changed)["text"][0]["value"] == "plum"
        assert ids(page(writer, reader, "search", index, **rare)) == [
            key for key in special if key not in (removed, changed)]
        if generation == 3:
            reader("compact", index)


def columns(writer, reader, index):
    # Exercise dictionary tags and compressed tag blocks, including a one-row tail.
    docs = [dict(id=f"海:{i}", text=[dict(name="title", value="café"), dict(name="body", value=f"tea {i}")],
                 tags=[dict(name="group", value=str(i % 4)), dict(name="label", value=f"item {i}")],
                 numbers=[dict(name="price", value=i - 128)], stored=f"source {i}") for i in range(513)]
    writer("commit", index, documents=docs)
    wire = int.from_bytes((index / "seg-1.th").read_bytes()[4:8], "little")
    assert wire & 0x14000000 == 0x14000000  # Packed directory with split tag columns.
    assert reader("verify", index)["documents"] == len(docs)
    for i in (127, 128, 512):
        doc = docs[i]
        assert reader("header", index, doc["id"]) == {k: doc[k] for k in ("id", "tags", "numbers")}
        assert reader("get", index, doc["id"]) == doc
    result = page(writer, reader, "search", index, clauses=[dict(field="title", text="café")],
                  tags=[dict(name="group", value="0")], ranges=[dict(name="price", low=-4, high=4)],
                  sort="price", ascending=True)
    assert ids(result) == ["海:124", "海:128", "海:132"]


def mapped_columns(writer, reader, index, previous):
    def documents(prefix):
        return [dict(id=f"{prefix}🌱:{i:04d}",
                     text=[dict(name="title", value="café"), dict(name="body", value=f"tea {i}")],
                     tags=[dict(name="path", value=f"repo/{i % 7}"), dict(name="label", value=f"item {i}")],
                     numbers=[dict(name="stamp", value=i - 512)], stored=f"source {i}")
                for i in range(1025)]

    old = documents("a")
    new = documents("海")
    if previous:
        previous("commit", index, documents=old)
        assert not int.from_bytes((index / "CURRENT").read_bytes()[4:8], "little") & 0x20000000
        assert reader("verify", index)["documents"] == len(old)
    else:
        old = []
    generation = writer("commit", index, documents=new)["generation"]
    for path in (index / "CURRENT", index / f"seg-{generation}.th"):
        assert int.from_bytes(path.read_bytes()[4:8], "little") & 0x34000000 == 0x34000000
    if previous:
        before = (index / "CURRENT").read_bytes()
        previous("verify", index, reject=True)
        previous("commit", index, documents=documents("x")[:1], reject=True)
        assert (index / "CURRENT").read_bytes() == before
    reader("commit", index, deletes=[new[1022]["id"]], documents=[dict(new[1015], stored="updated")])
    assert writer("get", index, new[1015]["id"])["stored"] == "updated"
    expected = sorted((doc for doc in old + new if doc["id"] != new[1022]["id"]
                       and doc["tags"][0]["value"] == "repo/0" and doc["numbers"][0]["value"] > 0),
                      key=lambda d: (-d["numbers"][0]["value"], d["id"]))
    for compact in (False, True):
        if compact:
            reader("compact", index)
        assert page(writer, reader, "verify", index)["documents"] == len(old) + len(new) - 1
        result = page(writer, reader, "search", index, tie_break="stamp", offset=1, limit=17,
                      tag_filters=[dict(name="path", include=["/0", "/1"], exclude=["/1"], substring=True)],
                      ranges=[dict(name="stamp", low=-(2**63), high=0, exclude=True)])
        assert result["total"] == len(expected) and ids(result) == [d["id"] for d in expected[1:18]]
        assert page(writer, reader, "get", index, new[1024]["id"]) == new[1024]


def typed(writer, reader, index):
    schema = dict(fields=[dict(name="price", kind="U64"), dict(name="meta", kind="Json")])
    docs = [dict(id=key, source=json.dumps(dict(price=price, meta=dict(delta=delta))))
            for key, price, delta in [("low", 7, -3), ("high", 2**63 + 1, 4)]]
    writer("import-json", index, schema=schema, documents=docs)
    reader("import-json", index, schema=schema, deletes=["low"],
           documents=[dict(id="bad", source='{"price":-1}')], reject=True)
    assert reader("verify", index)["generation"] == 1
    assert reader("fast-values", index, field="price", id="high") == [{"U64": {"value": 2**63 + 1}}]
    for query, key in [(f"price:{2**63 + 1}", "high"), ('meta:["delta"]@i64:-3', "low")]:
        assert ids(page(writer, reader, "query-typed", index, query)) == [key]

    segment = index / "seg-1.th"
    data = bytearray(segment.read_bytes())
    data[len(data) // 2] ^= 1
    segment.write_bytes(data)
    assert "corrupt index" in reader("verify", index, reject=True)


def extensions(writer, reader, index):
    schema = dict(fields=[dict(name="host", kind="IpMapped", fast=True),
                          dict(name="meta", kind="Json", fast=True, expand_dots=True, infer_dates=True)])
    for generation, (run, key, host, date) in enumerate([
            (writer, "a", "192.0.2.1", "1969-12-31T23:59:59.999Z"),
            (reader, "b", "::ffff:c000:201", "1970-01-01T01:00:00.250+01:00")], 1):
        source = json.dumps(dict(host=host, meta={"event.at": date}))
        receipt = run("import-json", index, schema=schema, documents=[dict(id=key, source=source)])
        assert receipt["generation"] == generation
    for generation in (2, 3):
        if generation == 3:
            reader("compact", index)
        assert page(writer, reader, "verify", index)["generation"] == generation
        wire = int.from_bytes((index / "CURRENT").read_bytes()[4:8], "little")
        assert wire & 0x300ff == 0x3000b
        for op, expected in [("host:192.0.2.1", ["a", "b"]), ('host:CIDR("192.0.2.0/24")', ["a", "b"]),
                             ('meta:["event","at"]@date:[-1 TO -1]', ["a"]),
                             ('meta:["event","at"]@date:[250 TO 250]', ["b"])]:
            query = page(writer, reader, "parse-index", index, text=op, options={"extended_operators": True})
            assert ids(page(writer, reader, "search", index, **query)) == expected
        for key, ms in (("a", -1), ("b", 250)):
            values = page(writer, reader, "fast-json", index, id=key, field="meta",
                          keys=["event", "at"], kind="Date")
            assert values["values"] == [{"Date": {"value": ms}}]
            page(writer, reader, "get-typed", index, key)


SCHEMA = dict(fields=[dict(name="body", kind="Text"),
                      dict(name="dense", kind="Bytes", indexed=False, stored=True, fast=True)])


def document(word):
    return dict(id=word, fields=[dict(name="body", value=dict(Text=dict(value=word)))])


def learned(writer, reader, index):
    model = index.with_suffix(".thl")
    corpus = [word + " pedals road commute" for word in ("bike", "bicycle", "cycling", "cyclist")]
    corpus += [word + " harbor ocean tide" for word in ("boat", "ship", "ferry", "sailing")]
    info = writer("train-model", model, documents=corpus, options=dict(dimensions=2, iterations=24))
    assert info["model"].startswith("lsa-v1:") and reader("model-info", model) == info
    embedding = writer("encode-text", model, text="bicycle")
    compare(embedding, reader("encode-text", model, text="bicycle"))
    assert embedding["model"] == info["model"] and len(embedding["values"]) == 2
    for generation, (run, words) in enumerate([(writer, ["cycling"]), (reader, ["sailing", "skateboard"])], 1):
        batch = dict(schema=SCHEMA, documents=[document(word) for word in words])
        receipt = run("commit-text", index, model, batch=batch)
        assert receipt == dict(generation=generation, embedded=1, model=info["model"])
    assert writer("verify", index)["documents"] == 3
    assert ids(page(writer, reader, "knn", index, embedding=embedding, k=1)) == ["cycling"]
    semantic = page(writer, reader, "search-text", index, model, text="bicycle", k=1)
    assert ids(semantic) == ["cycling"] and semantic["hits"][0]["vector"]["score"] > .99
    fused = page(writer, reader, "search-text", index, model, text="cycling", k=1)
    hit, = fused["hits"]
    assert hit["id"] == "cycling" and hit["vector"]["rank"] == hit["lexical"]["rank"] == 1
    assert ids(page(writer, reader, "search-text", index, model, text="skateboard")) == ["skateboard"]
    reader("compact", index)
    assert writer("verify", index)["documents"] == 3
    assert ids(page(writer, reader, "search-text", index, model, text="boat", k=1)) == ["sailing"]
    model.write_bytes(model.read_bytes()[:20])
    reader("model-info", model, reject=True)


def vectors(writer, reader, index):
    def vector(*values):
        return dict(field="dense", model="example/v1", values=values)

    docs = [dict(document(word), embeddings=[v]) for word, v in
            [("kitten", vector(.8, .6)), ("cat", vector(1, 0)), ("stone", vector(-1, 0))]]
    writer("commit-vectors", index, schema=SCHEMA, documents=docs)
    reader("knn", index, embedding=vector(1, 0, 0), reject=True)
    reader("knn", index, embedding=vector(0, 0), reject=True)
    nearest = page(writer, reader, "knn", index, embedding=vector(1, 0))
    assert ids(nearest) == ["cat", "kitten", "stone"]
    compare([h["score"] for h in nearest["hits"]], [1., .8, -1.])
    fused = page(writer, reader, "hybrid", index, embedding=vector(1, 0),
                 lexical=dict(clauses=[dict(field="body", text="kitten")]), k=2)
    assert ids(fused) == ["kitten", "cat"]
    compare(fused["hits"][0]["score"], 1 / 61 + 1 / 62)

    graph = index.with_suffix(".ann")
    assert writer("build-ann", index, graph, field="dense", model="example/v1", dimensions=2)["vectors"] == 3
    query = dict(embedding=vector(1, 0), k=3)
    ann = page(writer, reader, "ann-knn", index, graph, query=query)
    compare(ann["hits"], nearest["hits"])
    reader("commit-vectors", index, schema=SCHEMA, deletes=["cat"],
           documents=[dict(document("stone"), embeddings=[vector(1, 0)])])
    assert reader("sync-ann", index, graph)["changes"] == dict(upserts=1, deletes=1, unchanged=1)
    assert writer("sync-ann", index, graph)["changes"] == dict(upserts=0, deletes=0, unchanged=2)
    assert ids(page(writer, reader, "ann-knn", index, graph, query=query)) == ["stone", "kitten"]
    for mode, word, coordinates in (("I8", "puma", [.75, -.25]), ("F32", "moon", [-.3, .15])):
        writer("commit-vectors", index, schema=SCHEMA, storage=mode,
               documents=[dict(document(word), embeddings=[vector(*coordinates)])])
        compare(writer("get-typed", index, word), reader("get-typed", index, word))
    assert reader("sync-ann", index, graph)["changes"] == dict(upserts=2, deletes=0, unchanged=2)
    cutoff = dict(embedding=vector(1, 0), min_cosine=.9)
    nearest = page(writer, reader, "knn", index, **cutoff)
    assert ids(nearest) == ["stone", "puma"] and nearest["total"] == 2
    compare(page(writer, reader, "ann-knn", index, graph, query=cutoff)["hits"], nearest["hits"])


def passages(writer, reader, index):
    def batch(text):
        return dict(scope="chat", model="v1", dimensions=2, storage="I8", options=dict(max_bytes=7),
                    sources=[dict(id="a", messages=[dict(id="m", role="user", text=text)])])

    text = "café海🌏"
    initial = batch(text)
    plan = writer("plan-passages", index, **initial)
    vectors = [dict(p, values=[.75, -.25] if p["ordinal"] else [0, 1]) for p in plan["inputs"]]
    writer("commit-passages", index, batch=initial, vectors=vectors)
    graph = index.with_suffix(".ann")
    writer("build-ann", index, graph, field="dense", model="v1", dimensions=2, quantized=True)
    query = dict(scope="chat", embedding=dict(field="dense", model="v1", values=[1, 0]),
                 k=1, window=1, second_match=True)
    assert reader("search-passages", index, **dict(query, scope="other"))["hits"] == []

    def check(ordinal, start):
        result = page(writer, reader, "search-passages", index, **query)
        hit, = result["hits"]
        assert result["candidates"] == 1 and hit["source"] == "a"
        assert hit["vector"]["score"] > .9
        assert hit["passage"] == dict(ordinal=ordinal, text="海🌏", parts=[
            dict(message_id="m", role="user", start=start, end=start + 7)])
        before, = hit["before"]
        assert before["ordinal"] == ordinal - 1 and before["text"] == "café"
        assert hit["second_match"]["passage"] == before
        compare(result, page(writer, reader, "ann-passages", index, graph, query=query, search=dict(ef=1)))

    check(1, 5)
    edit = batch("orange!" + text)
    change, = page(writer, reader, "plan-passages", index, **edit)["inputs"]
    assert change == dict(source="a", ordinal=0, text="orange!")
    receipt = reader("commit-passages", index, batch=edit, vectors=[dict(change, values=[-1, 0])])
    assert (receipt["encoded"], receipt["reused"]) == (1, 2)
    reader("compact", index)
    check(2, 12)


def main():
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("target")
    parser.add_argument("--emulator")
    parser.add_argument("--previous", help="optional native 0.6 CLI for mixed generations and downgrade checks")
    args = parser.parse_args()
    host = cli(args.host)
    target = cli(args.emulator, args.target) if args.emulator else cli(args.target)
    for writer, reader in [(host, target), (target, host)]:
        with TemporaryDirectory(prefix="th-cross-") as root:
            for check in (flat, columns, typed, extensions, learned, vectors, passages):
                check(writer, reader, Path(root) / check.__name__)
            mapped_columns(writer, reader, Path(root) / "mapped", cli(args.previous) if args.previous else None)
    print("Cross-platform CLI checks passed in both directions")


if __name__ == "__main__":
    main()
