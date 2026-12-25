"""Compare a migrated index with a separate v1 reference."""

import json
import math
from pathlib import Path
import struct
import subprocess
import sys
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


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("checks require Python assertions")
    if len(sys.argv) not in (3, 4):
        raise SystemExit("usage: python3 -ISB tests/migration.py ./th-v1 [./th-v2] ./th")
    v1, *middle, th = [Path(arg).resolve(strict=True) for arg in sys.argv[1:]]
    with tempfile.TemporaryDirectory(prefix="tallyho-migration-") as directory:
        exercise(v1, th, Path(directory) / "direct")
        if middle:
            exercise(v1, th, Path(directory) / "mixed", middle[0])
    print("Migration: legacy reads, mixed segments, analyzer rejection and v3 compaction passed")
