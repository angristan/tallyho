"""Optional: python3 -ISB tests/cross_platform.py ./th ./arm-wrapper
Or: python3 -ISB tests/cross_platform.py ./th ./th-arm64 --emulator qemu-aarch64
Both commands must see the same temporary directory.
"""

import argparse
import json
import math
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import zlib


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

    # More than 16,384 green rows select the dense factor table.
    segments = [("a", 4100), ("z", 12675)]
    total = sum(count for _, count in segments)
    special = []
    green = []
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
            elif i % 128 == 15:
                text = "blue " + "green " * 16 + "pad " * 64
            if "green" in text:
                green.append(key)
                if i % 4:
                    text += " teal"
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
    # Require exactly the same binary32 values, including the phrase
    # contribution and the accumulation order of the disjunction.
    precision = dict(tantivy_stats=True, tantivy_norms=True, tantivy_f32=True, limit=20,
                     clauses=clauses + [dict(field="body", text="blue green", kind="phrase"),
                                        dict(field="body", text="teal")])
    rounded = writer("search", index, **precision)
    assert rounded == reader("search", index, **precision) and rounded["total"] == total
    assert rounded["hits"] == reader("top", index, **precision)
    for hit in rounded["hits"]:
        assert hit["score"] == struct.unpack("<f", struct.pack("<f", hit["score"]))[0]
    assert rounded["hits"] != writer("search", index, **dict(precision, tantivy_f32=False))["hits"]
    terms = [dict(field="body", text=t) for t in ("green", "teal", "blue", "teal")]
    union = dict(precision, clauses=terms, offset=13)
    counted = writer("search", index, **union)
    assert counted == reader("search", index, **union) and counted["hits"]
    assert counted["hits"] == reader("top", index, **union)
    # Repeated dense scorers, missing lanes and unequal ID spans. Even
    # when every contribution underflows, zero-score hits must survive.
    assert len(green) >= 16384
    for boost in (1.0, 0.25, 5e-324):
        union = [dict(field="body", text=t, boost=boost) for t in ("green", "teal", "green")]
        first = page(writer, reader, "search", index, clauses=union, limit=21, offset=3)
        assert first["total"] == len(green)
        other = writer("top", index, clauses=union, limit=21, offset=3)
        assert [h["id"] for h in other] == ids(first)
        assert [struct.pack("<d", h["score"]) for h in other] == [
            struct.pack("<d", h["score"]) for h in first["hits"]]
        if boost < 1e-300:
            assert ids(first) == green[3:24]
            assert all(struct.pack("<d", h["score"]) == bytes(8) for h in first["hits"])
        else:
            assert all(hit["score"] > 0 for hit in first["hits"])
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
        counted = page(writer, reader, "search", index, clauses=clauses, limit=20)
        assert counted["total"] == total - 2
        assert not {removed, changed}.intersection(ids(counted))
        compare(counted["hits"], page(writer, reader, "top", index, clauses=clauses, limit=20))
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


def position_patterns(writer, reader, index, previous):
    def patterns(name):
        return bool(int.from_bytes((index / name).read_bytes()[4:8], "little") & 0x40000000)

    def documents(prefix, offset):
        return [dict(id=f"{prefix}:{i:04d}",
                     text=[dict(name="title", value="café"),
                           dict(name="body", value=("green hot tea leaf " if i % 2 else "green tea tea leaf ") * 4)],
                     tags=[dict(name="group", value="tea")], numbers=[dict(name="stamp", value=i * 3 + offset)],
                     stored=f"source {prefix} {i}") for i in range(1024)]

    def check(left, right, batches):
        count = sum(map(len, batches))
        assert page(left, right, "verify", index)["documents"] == count
        title = dict(clauses=[dict(field="title", text="café")])
        assert page(left, right, "search", index, **title)["total"] == count
        result = page(left, right, "search", index, clauses=[dict(field="body", kind="phrase", text="tea tea")],
                      sort="stamp", ascending=True, limit=2 * len(batches))
        assert result["total"] == sum((len(batch) + 1) // 2 for batch in batches)
        assert ids(result) == [batch[i]["id"] for i in (0, 2) for batch in batches]
        for batch in batches:
            assert page(left, right, "get", index, batch[-1]["id"]) == batch[-1]

    def snapshot():
        return {p: p.read_bytes() for p in index.rglob("*") if p.is_file()}

    batches = [documents(prefix, offset) for offset, prefix in enumerate("abc")]
    previous("commit", index, documents=batches[0])
    assert not patterns("CURRENT") and not patterns("seg-1.th")
    check(previous, reader, batches[:1])
    for generation, batch in enumerate(batches[1:], 2):
        writer("commit", index, documents=batch)
        assert patterns("CURRENT") and patterns(f"seg-{generation}.th")
    check(writer, reader, batches)

    # Keep 1023 rows, including matches from all three segments.
    deleted = [doc["id"] for batch in batches for doc in batch[341:]]
    reader("commit", index, deletes=deleted)
    live = [batch[:341] for batch in batches]
    check(writer, reader, live)
    assert patterns("CURRENT")
    for batch in batches:
        writer("get", index, batch[342]["id"], reject=True)

    before = snapshot()
    for op, request in [("verify", {}), ("search", dict(clauses=[dict(field="title", text="café")])),
                        ("commit", dict(deletes=[live[0][0]["id"]])), ("compact", {})]:
        assert "unsupported index version" in previous(op, index, reject=True, **request)
        assert snapshot() == before, op

    generation = reader("compact", index)["generation"]
    assert not patterns("CURRENT") and not patterns(f"seg-{generation}.th")
    check(writer, previous, live)
    for batch in batches:
        previous("get", index, batch[342]["id"], reject=True)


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


def document(word, text=None):
    return dict(id=word, fields=[dict(name="body", value=dict(Text=dict(value=text or word)))])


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


def notes(writer, reader, index):
    question = "Combien de boîtes pour R8-4 ?"
    clauses = page(writer, reader, "question-clauses", text=question)
    assert any(c["text"] == "boîtes" for c in clauses)
    writer("commit-typed", index, schema=SCHEMA, documents=[
        document("weight", "R8-4 : 6 kg."), document("count", "R8-4 : six boîtes.")])
    for key, decision in (("weight", "MissingValue"), ("count", "Show")):
        result = page(writer, reader, "search-notes", index, k=1,
                      lexical=dict(clauses=clauses, allowed_ids=[key]),
                      evidence=dict(text=question, intent="Expanded"))
        assert ids(result) == [key] and result["answer"] == decision


def vectors(writer, reader, index):
    def vector(*values):
        return dict(field="dense", model="example/v1", values=values)

    docs = [dict(document("kitten"), embeddings=[vector(.8, .6)]),
            dict(document("cat"), embeddings=[vector(1, 0)]),
            dict(document("stone", "stone AX-23"), embeddings=[vector(-1, 0)])]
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

    def hybrid(**request):
        result = page(writer, reader, "hybrid", index, **request)
        compare(result, page(writer, reader, "ann-hybrid", index, graph, query=request))
        return result

    lexical = dict(clauses=[dict(field="body", text="kitten")])
    relative = dict(query, lexical=lexical, fusion="Relative", vector_weight=1.5)
    ranked = hybrid(**relative)
    assert ids(ranked) == ["kitten", "cat", "stone"]
    compare([h["score"] for h in ranked["hits"]], [2.35, 1.5, 0.])
    preferred = dict(relative, k=1, evidence=dict(text="Find AX-23"))
    compare(hybrid(**preferred)["hits"], [dict(ranked["hits"][2], promoted="Literal")])
    check = hybrid(**preferred, answer={})
    assert check.pop("answer") == "Weak"
    compare(check, hybrid(**preferred))
    for question, decision in (("Find AX-23", "Show"), ("What time for AX-23?", "MissingValue"),
                               ("Find AX-23+", "MissingCode"), ("Find AX-23 or AX-23+", "Ambiguous")):
        request = dict(preferred, embedding=vector(-1, 0), evidence=dict(text=question), lexical_weight=0)
        assessed = hybrid(**request, answer={})
        assert ids(assessed) == ["stone"] and assessed.pop("answer") == decision
        compare(assessed, hybrid(**request))
    reader("hybrid", index, **relative, answer={}, reject=True)
    filtered = hybrid(**dict(preferred, lexical=dict(lexical, allowed_ids=["cat", "kitten"])))
    assert filtered["candidates"] == 2 and ids(filtered) == ["cat"]
    compare(filtered["hits"], [ranked["hits"][1]])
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


def packed_cosines(writer, reader, index, previous):
    # Keep cancellation-sensitive rounding identical to the decoded scorer,
    # including a final coordinate outside a complete block.
    def vector(values):
        return dict(field="dense", model="precise", values=values)

    query = dict(embedding=vector([1] * 129), k=65)
    index.mkdir()
    for mode in ("F32", "F64"):
        path = index / mode
        docs = [dict(document(f"v{i}"), embeddings=[vector([1, 1e-17, -1, 1e-17] * 32 + [i * 1e-18])])
                for i in range(65)]
        writer("commit-vectors", path, schema=SCHEMA, storage=mode, documents=docs)
        expected = writer("knn", path, **query)
        assert expected["total"] == 65 and len(expected["hits"]) == 65
        assert expected == reader("knn", path, **query)
        if previous:
            assert expected == previous("knn", path, **query)


def wide_vectors(writer, reader, index, previous):
    # Exercise complete SIMD blocks and a tail in quantized construction.
    def vector(i):
        return dict(field="dense", model="codes/v1",
                    values=[((i + 3) * (j + 5) + j * j) % 255 - 127 for j in range(129)])

    docs = [dict(document(f"v{i}"), embeddings=[vector(i)]) for i in range(96)]
    writer("commit-vectors", index, schema=SCHEMA, storage="I8", documents=docs)
    options = dict(field="dense", model="codes/v1", dimensions=129, neighbors=5, quantized=True)
    a, b = index.with_suffix(".a.ann"), index.with_suffix(".b.ann")
    writer("build-ann", index, a, **options)
    reader("build-ann", index, b, **options)
    assert a.read_bytes() == b.read_bytes()
    query = dict(embedding=vector(47), k=10)
    exact = page(writer, reader, "knn", index, **query)
    assert ids(exact)[0] == "v47"
    compare(page(writer, reader, "ann-knn", index, a, query=query)["hits"], exact["hits"])
    # Apply the same mapped replacement and then a bulk deletion to
    # independent caches on each architecture. THA and THG stay at v1.
    for edit, changes in [
        (dict(documents=[dict(document("v1"), embeddings=[vector(111)])]),
         dict(upserts=1, deletes=0, unchanged=95)),
        (dict(deletes=[f"v{i}" for i in range(0, 96, 3)]),
         dict(upserts=0, deletes=32, unchanged=64)),
    ]:
        reader("commit-vectors", index, schema=SCHEMA, storage="I8", **edit)
        assert writer("sync-ann", index, a)["changes"] == changes
        assert reader("sync-ann", index, b)["changes"] == changes
        assert a.read_bytes() == b.read_bytes()
        exact = page(writer, reader, "knn", index, **query)
        ann = page(writer, reader, "ann-knn", index, a, query=query)
        compare(ann["hits"], exact["hits"])
        if previous:
            compare(previous("ann-knn", index, b, query=query)["hits"], exact["hits"])


def small_commits(writer, reader, index, previous):
    def append(client, i):
        doc = dict(id=f"d{i}", text=[dict(name="body", value=f"event {i}")])
        assert client("commit-with-payload", index, batch=dict(documents=[doc]),
                      payload=f"offset:{i}") == dict(generation=i)

    for i in range(1, 9):
        append(previous or writer, i)
    append(writer, 9)
    current = index / "CURRENT"
    pack = index / "seg-9.th"
    assert not pack.exists()
    assert page(writer, reader, "payload", index) == "offset:9"
    assert reader("commit", index) == dict(generation=10)
    append(reader, 11)
    assert pack.read_bytes()[:4] == b"THPK" and not (index / "seg-11.th").exists()
    assert page(writer, reader, "verify", index)["documents"] == 10
    assert page(writer, reader, "payload", index) == "offset:11"
    query = dict(clauses=[dict(field="body", text="event")])
    assert page(writer, reader, "search", index, **query)["total"] == 10
    if previous:
        before = {p.name: p.read_bytes() for p in index.iterdir()}
        for op in ("verify", "commit", "compact", "gc"):
            assert "unsupported index version" in previous(op, index, reject=True)
        assert before == {p.name: p.read_bytes() for p in index.iterdir()}
    assert writer("compact", index) == dict(generation=12)
    assert not pack.exists() and int.from_bytes(current.read_bytes()[4:8], "little") & 0x40000 == 0
    assert page(writer, reader, "verify", index)["documents"] == 10
    if previous:
        assert previous("payload", index) == "offset:11"
        assert previous("search", index, **query)["total"] == 10


def compressed_commits(writer, reader, index, previous):
    def append(client, i):
        doc = dict(id=f"d{i}", text=[dict(name="body", value=f"event {i}")])
        assert client("commit", index, documents=[doc]) == dict(generation=i)

    def run(count):
        raw = (index / "CURRENT").read_bytes()
        flags, header = struct.unpack_from("<II", raw, 4)
        assert struct.unpack_from("<III", raw, 12 + header) == (0, 8, count)
        return flags & 0xC0000, raw[24 + header:-32]

    for i in range(1, 11):
        append(previous or writer, i)
    flags, prior = run(2)
    if previous:
        assert flags == 0x40000
    assert page(writer, reader, "verify", index)["documents"] == 10
    append(writer, 11)
    flags, encoded = run(3)
    assert flags == 0xC0000
    stream = zlib.decompressobj()
    frames = stream.decompress(encoded[4:])
    assert stream.eof and not stream.unused_data and not stream.unconsumed_tail
    assert len(encoded) < len(frames) == int.from_bytes(encoded[:4], "little") <= 192 * 1024
    if previous:
        assert frames.startswith(prior)
        before = {p.name: p.read_bytes() for p in index.iterdir()}
        for op in ("verify", "commit", "compact", "gc"):
            assert "unsupported index version" in previous(op, index, reject=True)
        assert before == {p.name: p.read_bytes() for p in index.iterdir()}
    append(reader, 12)
    assert page(writer, reader, "verify", index)["documents"] == 12
    query = dict(clauses=[dict(field="body", text="event")], tantivy_f32=True)
    assert page(writer, reader, "search", index, **query)["total"] == 12
    assert writer("compact", index) == dict(generation=13)
    assert page(writer, previous or reader, "verify", index)["documents"] == 12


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
    edit = batch("AX-23!!" + text)
    change, = page(writer, reader, "plan-passages", index, **edit)["inputs"]
    assert change == dict(source="a", ordinal=0, text="AX-23!!")
    receipt = reader("commit-passages", index, batch=edit, vectors=[dict(change, values=[-1, 0])])
    assert (receipt["encoded"], receipt["reused"]) == (1, 2)
    reader("compact", index)
    check(2, 12)

    # The vector winner is café; only the preceding chunk contains the exact code.
    request = dict(query, embedding=dict(query["embedding"], values=[-.6, .8]))
    original, = page(writer, reader, "search-passages", index, **request)["hits"]
    assert original["passage"]["ordinal"] == 1 and "promoted" not in original
    request["evidence"] = dict(text="AX-23", intent="Literal")
    result = page(writer, reader, "search-passages", index, **request)
    compare(result, page(writer, reader, "ann-passages", index, graph, query=request))
    hit, = result["hits"]
    assert hit["id"] == original["second_match"]["id"] and hit["passage"]["text"] == "AX-23!!"
    assert hit["promoted"] == "Literal" and hit["passage"] == original["second_match"]["passage"]
    assert hit["second_match"]["id"] == original["id"] and hit["after"] == [original["passage"]]
    compare(hit["vector"], original["vector"])
    compare(hit["score"], original["score"])
    assert not page(writer, reader, "search-passages", index, **dict(request, scope="other"))["hits"]


def passage_catalog(writer, reader, index, old):
    """Keep 0.9 catalogs writable and reject a downgrade before altering v2."""
    def replace(run, path, text):
        batch = dict(scope="shop", options=dict(max_bytes=8),
                     sources=[dict(id="a", messages=[dict(id="m", role="user", text=text)])])
        run("commit-passages", path, batch=batch)
        return batch

    q = dict(scope="shop", lexical=dict(clauses=[dict(field="body", text="café")]))
    replace(old, index, "AX-23!!!café")
    page(old, reader, "search-passages", index, **q)
    replace(writer, index, "AX-24!!!café")
    reader("compact", index)
    hit, = page(old, reader, "search-passages", index, **q)["hits"]
    assert "continues" not in hit["before"][0]["parts"][0]
    replace(old, index, "AX-25!!!café")
    page(old, writer, "search-passages", index, **q)

    fresh = index.with_suffix(".v2")
    batch = replace(writer, fresh, "AX-25!!!café")
    hit, = page(writer, reader, "search-passages", fresh, **q)["hits"]
    assert hit["before"][0]["parts"][0]["continues"] is True
    before = (fresh / "CURRENT").read_bytes()
    batch["sources"][0]["messages"][0]["text"] = "changed"
    assert "unsupported" in old("search-passages", fresh, reject=True, **q)
    assert "unsupported" in old("commit-passages", fresh, batch=batch, reject=True)
    assert (fresh / "CURRENT").read_bytes() == before


def main():
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("target")
    parser.add_argument("--emulator")
    parser.add_argument("--previous", help="optional native 0.6 CLI for mixed generations and downgrade checks")
    parser.add_argument("--previous-07", help="optional native 0.7 CLI for position dictionary upgrade and downgrade checks")
    parser.add_argument("--previous-09", help="optional native 0.9 CLI for passage catalog interoperability")
    parser.add_argument("--previous-010", help="optional native 0.10 CLI for ANN and manifest downgrade checks")
    parser.add_argument("--previous-011", help="optional native 0.11 CLI for compressed manifest upgrades")
    args = parser.parse_args()
    host = cli(args.host)
    target = cli(args.emulator, args.target) if args.emulator else cli(args.target)
    for writer, reader in [(host, target), (target, host)]:
        with TemporaryDirectory(prefix="th-cross-") as root:
            for check in (flat, columns, typed, extensions, learned, notes, vectors, passages):
                check(writer, reader, Path(root) / check.__name__)
            for check in (wide_vectors, small_commits):
                check(writer, reader, Path(root) / check.__name__, cli(args.previous_010) if args.previous_010 else None)
            packed_cosines(writer, reader, Path(root) / "cosines", cli(args.previous_011) if args.previous_011 else None)
            compressed_commits(writer, reader, Path(root) / "compressed", cli(args.previous_011) if args.previous_011 else None)
            mapped_columns(writer, reader, Path(root) / "mapped", cli(args.previous) if args.previous else None)
            if args.previous_07:
                position_patterns(writer, reader, Path(root) / "patterns", cli(args.previous_07))
            if args.previous_09:
                passage_catalog(writer, reader, Path(root) / "catalog", cli(args.previous_09))
    print("Cross-platform CLI checks passed in both directions")


if __name__ == "__main__":
    main()
