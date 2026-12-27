"""Compare index migrations with earlier writers and pre-extension readers."""

import argparse
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib


def run(binary, root, op, *args, data=None, reject=None):
    result = subprocess.run([binary, op, root, *args], input=json.dumps(data),
                            capture_output=True, text=True, timeout=15)
    if reject:
        assert result.returncode == 1 and not result.stdout, result
        assert result.stderr.strip() == "th: " + reject, result
        return
    assert result.returncode == 0, result
    return json.loads(result.stdout)


def document(key, title, stored):
    return {"id": key, "text": [{"name": "title", "value": title}],
            "tags": [{"name": "source", "value": "archive"}],
            "numbers": [{"name": "offset", "value": -7}], "stored": stored}


def files(root):
    return {p.name: p.read_bytes() for p in root.iterdir() if p.name != "LOCK"}


def check_format(raw, magic, version):
    assert struct.unpack_from("<4sI", raw) == (magic, version)


def manifest(raw, version, ids):
    check_format(raw, b"THCM", version)
    assert struct.unpack_from("<I", raw, 8)[0] == len(raw) - 16
    assert raw[-4:] == struct.pack("<I", zlib.crc32(raw[:-4]))
    expected = ids if version == 1 else {
        "segments": ids, "payload": "", "analyzer": {"language": "simple", "synonyms": []}}
    assert json.loads(raw[12:-4]) == expected, raw[12:-4]


def check_v2_damage(th, root):
    segment = root / "seg-2.th"
    raw = segment.read_bytes()
    end = 12 + struct.unpack_from("<I", raw, 8)[0]
    try:
        segment.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        run(th, root, "stats", reject="corrupt index")
        for key in ("terms", "rows"):
            meta = json.loads(raw[12:end])
            entry = meta[key][0]
            damaged = bytearray(raw)
            damaged[end + entry["offset"]] ^= 0x80
            segment.write_bytes(damaged)
            run(th, root, "stats")
            run(th, root, "verify", reject="corrupt index")
            if key == "terms":
                run(th, root, "query", entry["word"], reject="corrupt index")
            else:
                run(th, root, "get", entry["id"], reject="corrupt index")

            # Isolate bounds validation from the metadata CRC check.
            entry["offset"] = 2**64 - 1
            header = json.dumps(meta, separators=(",", ":")).encode()
            frame = raw[:8] + struct.pack("<I", len(header)) + header
            segment.write_bytes(frame + raw[end:-4] + struct.pack("<I", zlib.crc32(frame)))
            run(th, root, "stats", reject="corrupt index")
    finally:
        segment.write_bytes(raw)


def exercise(v1, th, tmp, v2=None):
    tmp.mkdir()
    reference, root = tmp / "reference", tmp / "migration"
    keep = document("keep", "common red fox", "Café déjà vu\n" * 512)
    old = document("edit", "common obsolete", "old revision")
    gone = document("gone", "common removed", "deleted revision")
    edited = document("edit", "common blue fox", "new revision")
    added = document("add", "common red fox jumps", "new document")
    initial = {"documents": [keep, old, gone]}
    delta = {"documents": [edited, added], "deletes": ["gone"]}

    def compare(generation, segments, documents):
        stats = run(th, root, "verify")
        assert (stats["generation"], stats["segments"], stats["documents"]) == (
            generation, segments, len(documents)), stats
        headers = [{key: doc[key] for key in ("id", "tags", "numbers")} for doc in documents]
        actual_headers = run(th, root, "headers")
        assert sorted(actual_headers, key=lambda h: h["id"]) == sorted(headers, key=lambda h: h["id"]), actual_headers
        common = {"clauses": [{"field": "title", "kind": "term", "text": "common"}]}
        buckets = run(th, root, "aggregate", data={
            "query": common, "aggregation": {"levels": [{"kind": "terms", "field": "source"}]}})
        assert [(b["path"], b["count"]) for b in buckets] == [(["archive"], len(documents))]
        for doc in documents:
            snippet = run(th, root, "snippet", data={
                "query": common, "field": "title", "id": doc["id"]})
            assert snippet["text"] == doc["text"][0]["value"], snippet
            assert snippet["spans"] == [{"start": 0, "end": 6}], snippet
            assert run(th, root, "get", doc["id"]) == doc
        if generation > 1:
            run(th, root, "get", "gone", reject="index or document not found")
        for kind, text in [("term", "common"), ("term", "obsolete"), ("term", "removed"),
                           ("term", "blue"), ("prefix", "fo"), ("phrase", "red fox")]:
            query = {"clauses": [{"field": "title", "kind": kind, "text": text}]}
            expected = run(v1, reference, "search", data=query)
            actual = run(th, root, "search", data=query)
            assert actual["generation"] == generation, actual
            assert actual["total"] == expected["total"] == len(actual["hits"]), (query, actual)
            for hit, other in zip(actual["hits"], expected["hits"], strict=True):
                assert hit["id"] == other["id"], (query, actual, expected)
                assert math.isclose(hit["score"], other["score"], rel_tol=1e-12), (query, hit, other)
            expression = {"term": text, "prefix": text + "*", "phrase": f'"{text}"'}[kind]
            parsed = run(th, root, "query", "title:" + expression)
            assert parsed == actual, (parsed, actual)
            assert run(th, root, "top", data=dict(query, limit=2)) == actual["hits"][:2]

    def append(writer, version, generation, batch, documents):
        before = files(root) if root.exists() else {}
        for binary, path in ((v1, reference), (writer, root)):
            assert run(binary, path, "commit", data=batch) == {"generation": generation}
        after = files(root)
        manifest(after["CURRENT"], version, list(range(1, generation + 1)))
        check_format(after[f"seg-{generation}.th"], b"THSG", version)
        for name, raw in before.items():
            if name != "CURRENT":
                assert after[name] == raw, name
        compare(generation, generation, documents)
        assert files(root) == after

    append(v1, 1, 1, initial, initial["documents"])
    live = [keep, edited, added]
    append(v2 or th, 2 if v2 else 3, 2, delta, live)
    generation = 2
    if v2:
        check_v2_damage(th, root)
        latest = document("add", "common blue fox jumps", "v3 replacement")
        live = [keep, edited, latest]
        generation = 3
        append(th, 3, generation, {"documents": [latest]}, live)

    mixed = files(root)
    if v2:
        run(v2, root, "commit", data={"deletes": ["keep"]}, reject="unsupported index version")
        assert files(root) == mixed
    run(th, root, "commit", data={"analyzer": {"language": "en"}, "deletes": ["keep"]},
        reject="invalid arguments, document or query")
    assert files(root) == mixed

    generation += 1
    assert run(th, root, "compact") == {"generation": generation}
    compacted = files(root)
    manifest(compacted["CURRENT"], 3, [generation])
    assert set(compacted) == {"CURRENT", f"seg-{generation}.th"}
    check_format(compacted[f"seg-{generation}.th"], b"THSG", 3)
    compare(generation, 1, live)


def guard_checks(previous, th, tmp):
    def rejected(root):
        state = files(root)
        for op in ("stats", "verify", "commit", "compact"):
            run(previous, root, op, data={"deletes": ["x"]}, reject="unsupported index version")
            assert files(root) == state, (root, op)

    root = tmp / "ordered"
    docs = [{"id": f"d{i:04}", "text": [{"name": "body", "value": "blue fox"}]}
            for i in range(4096)]
    run(previous, root, "commit-with-payload", data={"payload": "offset", "batch": {"documents": docs}})
    check_format(files(root)["CURRENT"], b"THCM", 3)
    assert run(th, root, "verify")["documents"] == len(docs)
    expected = run(previous, root, "query", "fox")
    assert run(th, root, "query", "fox") == expected
    run(th, root, "compact")
    for name in ("CURRENT", "seg-2.th"):
        check_format(files(root)[name], b"THCM" if name == "CURRENT" else b"THSG", 0x09000003)
    rejected(root)
    run(th, root, "commit", data={"deletes": ["d0000"]})
    rejected(root)
    assert run(th, root, "verify")["documents"] == 4095
    run(th, root, "compact")
    check_format(files(root)["CURRENT"], b"THCM", 3)
    assert run(previous, root, "verify")["documents"] == 4095
    assert run(previous, root, "payload") == "offset"
    run(previous, root, "commit", data={"documents": docs[:1]})
    assert run(th, root, "verify")["documents"] == 4096

    # Default JSON and ordinary IP retain the previous layout, even
    # after both writers have appended and the new writer has compacted.
    typed = tmp / "typed"
    fields = [{"name": "ip", "kind": "Ip"}, {"name": "meta", "kind": "Json", "fast": True}]
    source = json.dumps({"ip": "192.0.2.1", "meta": {"event.when": "2025-01-02T03:04:05Z"}})
    for i, writer in enumerate((previous, th)):
        run(writer, typed, "import-json", data={
            "schema": {"fields": fields}, "documents": [{"id": str(i), "source": source}]})
    for phase in ("mixed", "rewritten"):
        if phase == "rewritten":
            run(th, typed, "compact")
        assert run(previous, typed, "verify") == run(th, typed, "verify")
        for i in ("0", "1"):
            assert run(th, typed, "get-typed", i) == run(previous, typed, "get-typed", i)
        for query in ("ip:192.0.2.1", 'meta:["event.when"]@term:"2025"'):
            page = run(previous, typed, "query-typed", query)
            assert page["total"] == 2 and run(th, typed, "query-typed", query) == page

    for name, ip, options, bits in [
            ("mapped", "IpMapped", {}, 0x10000),
            ("explicit", "Ip", {"expand_dots": False}, 0x20000),
            ("dates", "Ip", {"infer_dates": True}, 0x20000),
            ("both", "IpMapped", {"expand_dots": True, "infer_dates": True}, 0x30000)]:
        guarded = tmp / name
        schema = {"fields": [dict(fields[0], kind=ip), dict(fields[1], **options)]}
        run(th, guarded, "import-json", data={
            "schema": schema, "documents": [{"id": "x", "source": source}]})
        for generation in (1, 2):
            if generation == 2:
                run(th, guarded, "compact")
            assert run(th, guarded, "verify")["documents"] == 1
            for filename in ("CURRENT", f"seg-{generation}.th"):
                version, = struct.unpack_from("<I", files(guarded)[filename], 4)
                assert version & 0x300ff == bits | 11
            rejected(guarded)
    print("Pre-extension reader: compatible JSON/IP, guarded reads and writes, full rewrite and downgrade passed")


def scale_guards(previous, th, tmp):
    """Upgrade the last flat-layout writer's indexes, preserving IDs and payload."""
    for kind, count, bits in (("ordered", 8192, 0x0B000000), ("packed", 100, 0x04000000),
                              ("columns", 513, 0x14000000)):
        root = tmp / f"upgrade-{kind}"
        docs = [dict(id=f"x{i:05}", text=[dict(name="body", value="blue fox")]) for i in range(count)]
        if kind != "ordered":
            for i, doc in enumerate(docs):
                doc.update(stored=f"source {i}", numbers=[dict(name="stamp", value=i - 4)],
                           tags=[dict(name="folder", value=f"/repo/{i % 5}"), dict(name="path", value=f"file-{i}")])
                doc["text"].append(dict(name="title", value="café"))
        run(previous, root, "commit-with-payload", data={"payload": "cursor", "batch": {"documents": docs}})
        state = files(root)
        check_format(state["CURRENT"], b"THCM", 0x01000003 if kind == "ordered" else 3)
        assert run(th, root, "verify") == run(previous, root, "verify")
        query = {"clauses": [{"field": "body", "text": "fox"}], "limit": 20}
        before = run(previous, root, "search", data=query)
        assert run(th, root, "search", data=query) == before and files(root) == state
        run(th, root, "compact")
        state = files(root)
        for name in ("CURRENT", "seg-2.th"):
            version, = struct.unpack_from("<I", state[name], 4)
            assert version & ~0x200 == bits | 3, (kind, name, hex(version))
        after = run(th, root, "search", data=query)
        assert after["hits"] == before["hits"] and after["total"] == count
        assert run(th, root, "verify")["documents"] == count
        assert run(th, root, "payload") == "cursor"
        for doc in (docs[0], docs[-1]):
            actual = run(th, root, "get", doc["id"])
            assert all(actual[key] == value for key, value in doc.items())
        for op in ("verify", "commit", "compact"):
            run(previous, root, op, data={"deletes": ["x00000"]}, reject="unsupported index version")
            assert files(root) == state
        # A small ordinary delta must carry the old segment guards forward.
        run(th, root, "commit", data={"deletes": ["x00000"]})
        state = files(root)
        run(previous, root, "commit", data={"documents": docs[:1]}, reject="unsupported index version")
        assert files(root) == state and run(th, root, "verify")["documents"] == count - 1
    print("Flat-layout reader: paged, impact, packed and column guards passed")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("checks require Python assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v1", nargs="?", help="optional format 1 writer")
    parser.add_argument("v2", nargs="?")
    parser.add_argument("current")
    parser.add_argument("--previous", help="0.1.0 CLI without the flat, mapped IP or JSON option guards")
    parser.add_argument("--ordered", help="CLI with flat directories before the scale extensions")
    args = parser.parse_args()
    if not (args.v1 or args.previous or args.ordered):
        parser.error("supply a format 1 writer, --previous or --ordered")
    th = Path(args.current).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="tallyho-migration-") as directory:
        if args.v1:
            v1 = Path(args.v1).resolve(strict=True)
            exercise(v1, th, Path(directory) / "direct")
            if args.v2:
                exercise(v1, th, Path(directory) / "mixed", Path(args.v2).resolve(strict=True))
            print("Migration: legacy reads, analyzer rejection and v3 compaction passed")
        if args.previous:
            guard_checks(Path(args.previous).resolve(strict=True), th, Path(directory))
        if args.ordered:
            scale_guards(Path(args.ordered).resolve(strict=True), th, Path(directory))
