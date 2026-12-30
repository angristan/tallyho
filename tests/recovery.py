"""Exercise publication boundaries with synthetic files and concurrent processes."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib


def frame(raw, metadata, data=b""):
    version = struct.unpack_from("<I", raw, 4)[0]
    assert version == 3
    if raw[:4] == b"THCM":
        metadata = {"segments": metadata, "analyzer": {"language": "simple", "synonyms": []}}
        metadata = json.dumps(metadata, separators=(",", ":")).encode()
    header = raw[:8] + struct.pack("<I", len(metadata)) + metadata
    return header + data + struct.pack("<I", zlib.crc32(header))


def changed(header, at, replacement, remove=None):
    if remove is None:
        remove = len(replacement)
    return header[:at] + replacement + header[at + remove:]


def check_directory(header, data):
    """Locate both sections independently for this one-row, two-term fixture."""
    generation, stored, fst, crc, rows, terms, deleted = struct.unpack_from("<Q6I", header)
    assert (generation, rows, terms, deleted) == (1, 1, 2, 0)
    assert zlib.crc32(data[-fst:]) == crc
    # Every varint in the fixture fits in one byte. Numbers are zigzag encoded.
    assert header[32:34] == b"\x011"
    assert header[34] == (len(data) - fst - stored) * 2 < 128
    assert header[39:49] == b"\x01\x05title\x04\x00\x00"
    assert header[49:57] == b"\x05title\x011"
    assert header[58] == 1
    assert header[63:76] == b"\x05title\x06common"
    assert header[77] == 1 and header[57] + header[76] == stored
    sections = [(0, header[57], 59, ("query", "1"), 0),
                (stored, header[34] >> 1, 35, ("get", "1"), zlib.crc32(b"1"))]
    for offset, length, at, _, seed in sections:
        assert struct.unpack_from("<I", header, at)[0] == zlib.crc32(data[offset:offset+length], seed)
    return sections


def exercise(th, root):
    def run(op, *args, data=None, reject=False):
        result = subprocess.run([th, op, root, *args], input=json.dumps(data),
                                capture_output=True, text=True, timeout=15)
        if reject:
            assert result.returncode == 1 and not result.stdout and result.stderr.startswith("th:"), result
            if isinstance(reject, str):
                assert result.stderr.strip() == "th: " + reject, result
            return
        assert result.returncode == 0, result
        return json.loads(result.stdout)

    def put(n):
        return run("commit", data={"documents": [
            {"id": str(n), "text": [{"name": "title", "value": "common " + str(n)}]}]})

    run("stats", reject="index or document not found")
    run("compact", reject="index or document not found")
    run("gc", reject="index or document not found")
    run("gc-staging", reject="index or document not found")
    assert not root.exists()
    target_dir = root.with_name("target")
    target_dir.mkdir()
    link = root.with_name("directory-link")
    link.symlink_to(target_dir, target_is_directory=True)
    for suffix in ("", "/", "///"):
        result = subprocess.run([th, "commit", str(link) + suffix], input="{}",
                                capture_output=True, text=True, timeout=15)
        assert result.returncode == 1 and not result.stdout and result.stderr.startswith("th:"), result
        assert not list(target_dir.iterdir())
    run("commit", data={"deletes": ["x", "x"]}, reject=True)
    assert not (root / "CURRENT").exists()
    assert root.stat().st_mode & 0o077 == 0
    assert put(1) == {"generation": 1}
    current = root / "CURRENT"
    segment = root / "seg-1.th"
    for path in (current, segment):
        assert path.stat().st_mode & 0o077 == 0
        raw = path.read_bytes()
        for bad in (b"", raw[:-1], raw + b"!", raw[:4] + b"\xff" + raw[5:],
                    raw[:12] + bytes([raw[12] ^ 1]) + raw[13:]):
            path.write_bytes(bad)
            run("stats", reject=True)
        path.unlink()
        run("stats", reject=True)
        if path == current:
            run("commit", data={"deletes": ["1"]}, reject="corrupt index")
            assert segment.exists()
        path.write_bytes(raw)

    before = current.read_bytes()
    for bad in ([1, 1], [1, 0], [1, 3], [0]):
        current.write_bytes(frame(before, bad))
        run("stats", reject=True)
    current.write_bytes(before)
    raw = segment.read_bytes()
    end = 12 + struct.unpack_from("<I", raw, 8)[0]
    original = raw[12:end]
    sections = check_directory(original, raw[end:-4])
    for meta in (
        changed(original, 0, struct.pack("<Q", 99)),
        *(changed(original, at, b"\xff" * 4) for at in (8, 12, 20, 24, 28)),
        changed(original, 32, b"\x81\x00", 1),  # non-canonical ID length
        changed(original, 33, b"\xff"),          # invalid ID
        changed(original, 34, b"\x00"),          # empty record
        changed(original, 39, b"\x02\x05title\x02", 1),
        changed(original, 46, b"\x01"),          # negative token count
        changed(original, 47, b"\x01\x05title\x01a", 1),
        changed(original, 48, b"\x02" + b"\x01n\x04" * 2, 1),
        changed(original, 57, b"\xff" * 10, 1),  # overflowing list length
        changed(original, 58, b"\x02"),          # df exceeds row count
        original[:-1], original + b"!",
    ):
        segment.write_bytes(frame(raw, meta, raw[end:-4]))
        run("stats", reject="corrupt index")

    # Lazy CRC verification must reject only the damaged section on lookup.
    for offset, length, at, command, seed in sections:
        data = bytearray(raw[end:-4])
        data[offset] ^= 0x80
        segment.write_bytes(frame(raw, original, data))
        assert run("stats")["documents"] == 1
        run(*command, reject="corrupt index")
        run("verify", reject="corrupt index")
        if command[0] == "get":
            assert run("query", "common")["total"] == 1
        else:
            assert run("get", "1")["id"] == "1"
        # Recompute both CRCs; malformed payloads must still fail to decode.
        data[offset] = 0
        crc = zlib.crc32(data[offset:offset + length], seed)
        meta = changed(original, at, struct.pack("<I", crc))
        segment.write_bytes(frame(raw, meta, data))
        run(*command, reject="corrupt index")
        run("verify", reject="corrupt index")
        assert run("headers")[0]["id"] == "1"
    damaged = bytearray(raw[end:-4])
    damaged[-1] ^= 1
    segment.write_bytes(frame(raw, original, damaged))
    run("stats", reject="corrupt index")
    segment.write_bytes(raw)
    assert run("verify")["documents"] == 1
    # A shared reader only needs read access to the existing lease file.
    paths = (root / "LOCK", current, segment, root)
    modes = [p.stat().st_mode & 0o777 for p in paths]
    try:
        for path in paths:
            path.chmod(0o500 if path == root else 0o400)
        assert run("verify")["documents"] == 1
        assert run("query", "common")["total"] == 1
        assert run("get", "1")["id"] == "1"
    finally:
        for path, mode in reversed(list(zip(paths, modes, strict=True))):
            path.chmod(mode)

    target = root / "other"
    segment.rename(target)
    segment.symlink_to(target)
    run("stats", reject="I/O failure")
    segment.unlink()
    target.rename(segment)

    current.write_bytes(frame(before, [1], b"unexpected"))
    run("stats", reject="corrupt index")
    current.write_bytes(frame(before, []))
    assert run("stats")["documents"] == 0
    assert put(1) == {"generation": 1}

    # Reconstruct a crash after sealing segment 2 but before replacing CURRENT.
    put(2)
    current.write_bytes(before)
    assert run("stats")["documents"] == 1
    abandoned = root / "seg-2.th"
    original_orphan = abandoned.read_bytes()
    link = root / "seg-3.th"
    link.symlink_to(abandoned)
    scratch = root / ".txn-0"
    scratch.mkdir()
    staged = scratch / "seg-2.th"
    staged.write_bytes(original_orphan)
    current.write_bytes(before[:-1])
    run("gc", reject="corrupt index")
    assert abandoned.read_bytes() == original_orphan
    current.write_bytes(before)
    assert run("gc") == dict(generation=1, removed=[2], skipped=[3], failed=[], synced=True)
    assert not abandoned.exists() and link.is_symlink()
    assert staged.read_bytes() == original_orphan and current.read_bytes() == before
    assert run("gc")["removed"] == []
    assert run("gc-staging") == {
        "removed": [], "busy": [], "unmarked": [0], "skipped": [], "unrecognized": 0, "failed": [], "synced": True}
    assert staged.read_bytes() == original_orphan and current.read_bytes() == before
    link.unlink()
    staged.unlink()
    scratch.rmdir()
    # A writer may also recover without an intervening collection.
    abandoned.write_bytes(original_orphan)
    assert put(3)["generation"] == 2
    run("get", "2", reject=True)
    assert run("get", "3")["id"] == "3"

    def reader(_):
        page = run("search", data={"clauses": [{"text": "common"}], "limit": 100})
        assert page["generation"] == page["total"] == len(page["hits"])
        assert len({h["id"] for h in page["hits"]}) == page["total"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [pool.submit(fn, i) for i in range(4, 20) for fn in (put, reader)]
        for job in jobs:
            job.result()
    assert run("stats")["documents"] == 18
    assert run("compact") == {"generation": 19}
    assert [p.name for p in root.glob("seg-*.th")] == ["seg-19.th"]
    assert run("query", "common")["total"] == 18
    # Alternate updates, deletions and compaction while fresh readers acquire
    # their leases. Every snapshot must contain all 18 original documents.
    def mutate(i):
        if i % 3 == 0:
            return run("compact")
        if i % 3 == 1:
            return put(100)
        return run("commit", data={"deletes": ["100"]})

    def read_during_merge():
        page = run("search", data={"clauses": [{"text": "common"}], "limit": 100})
        ids = {int(hit["id"]) for hit in page["hits"]}
        assert ids - {100} == {1, 3, *range(4, 20)}
        assert len(ids) == len(page["hits"]) == page["total"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        writes = []
        reads = []
        for i in range(18):
            writes.append(pool.submit(mutate, i))
            reads.append(pool.submit(read_during_merge))
            reads.append(pool.submit(run, "gc-staging"))
        collections = [pool.submit(run, "gc") for _ in range(4)]
        generations = [job.result()["generation"] for job in writes]
        assert sorted(generations) == list(range(20, 38))
        for job in reads:
            report = job.result()
            if report is not None:
                assert not report["removed"] and report["synced"]
        for job in collections:
            report = job.result()
            assert 19 <= report["generation"] <= 37
            assert not report["failed"] and not report["skipped"] and report["synced"]
    run("commit", data={"deletes": ["100"]})
    assert run("compact") == {"generation": 39}
    assert [p.name for p in root.glob("seg-*.th")] == ["seg-39.th"]
    assert run("query", "common")["total"] == 18
    assert run("verify")["documents"] == 18
    assert not list(root.glob(".txn-*"))
    print("Recovery: framing, invalid offsets, orphan collection and replacement, concurrent readers and writers passed")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("checks require Python assertions")
    with tempfile.TemporaryDirectory(prefix="tallyho-recovery-") as tmp:
        exercise(Path(sys.argv[1]).resolve(strict=True), Path(tmp) / "index")
