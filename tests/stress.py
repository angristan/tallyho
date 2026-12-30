"""Opt-in native CLI stress and process-crash checks. See docs/testing/stress.md."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
import fcntl
import json
import os
from pathlib import Path
import random
import signal
import struct
import subprocess
import sys
import tempfile
from threading import Barrier
from time import monotonic_ns


TIMEOUT = 60
WRITERS = 3
BATCHES = 8
COMMIT = "commit-with-payload"


def run(root, command, data=None, *args, gate=None, corrupt=False):
    # Feed through a file so the launch barrier never waits on a pipe buffer.
    with tempfile.TemporaryFile() as source:
        if data is not None:
            source.write(json.dumps(data).encode())
            source.seek(0)
        with subprocess.Popen([TH, command, root, *args], stdin=source,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                if gate:
                    gate.wait(TIMEOUT)
                out, err = child.communicate(timeout=TIMEOUT)
            except BaseException:
                child.kill()
                raise
    if corrupt:
        assert (child.returncode, out, err.strip()) == (1, b"", b"th: corrupt index"), (
            command, child.returncode, out[:200], err[:200])
        return
    assert child.returncode == 0, (command, child.returncode, err[:500])
    if command == "search-after":
        return [json.loads(line) for line in out.splitlines()]
    return json.loads(out)


def shipment(key, revision, lane):
    status = ("delayed", "delivered", "scheduled")[(revision + lane) % 3]
    place = ("Lyon", "Nantes", "Orléans", "Bordeaux")[lane % 4]
    text = f"Dispatch {key} revision {revision} {status} at {place} sorting depot {lane}"
    return dict(id=key, text=[dict(name="body", value=text)],
                tags=[dict(name="city", value=place), dict(name="state", value=status)],
                numbers=[dict(name="revision", value=revision)],
                stored=f"Route {lane}: scan {revision} for shipment {key}")


def batch(docs, payload, deletes=()):
    return dict(batch=dict(documents=docs, deletes=deletes), payload=payload)


def apply(live, request):
    for key in request["batch"]["deletes"]:
        live.pop(key, None)
    for doc in request["batch"]["documents"]:
        live[doc["id"]] = doc


def read_text(root, gate=None):
    query = dict(clauses=[dict(field="body", text="dispatch")], limit=4096)
    page = run(root, "search-highlighted", dict(query=query, fields=[
        dict(field="body", mode="snippet", width=256)]), gate=gate)
    rows = {h["hit"]["id"]: h["highlights"][0]["snippet"]["text"] for h in page["hits"]}
    assert len(rows) == len(page["hits"]) == page["total"], page["generation"]
    return page["generation"], rows


def read_delayed(root, gate=None):
    pages = run(root, "search-after", dict(clauses=[dict(field="body", text="delayed")],
                                           limit=61), gate=gate)
    first = pages[0]
    ids = set()
    for page in pages:
        assert page["generation"] == first["generation"] and page["total"] == first["total"]
        for hit in page["hits"]:
            assert hit["id"] not in ids, (first["generation"], hit["id"])
            ids.add(hit["id"])
    assert len(ids) == first["total"]
    return first["generation"], ids


def check_rows(generation, rows, live):
    if isinstance(rows, set):
        expected = {key for key, doc in live.items() if doc["tags"][1]["value"] == "delayed"}
        assert rows == expected, (generation, "delayed", sorted(rows ^ expected)[:5])
    else:
        assert rows.keys() == live.keys(), (generation, sorted(rows.keys() ^ live.keys())[:5])
        for key, doc in live.items():
            text = doc["text"][0]["value"]
            assert rows[key] == text, (generation, key, rows[key], text)


def verify(root, generation, live, payload):
    stats = run(root, "verify")
    assert (stats["generation"], stats["documents"]) == (generation, len(live)), stats
    assert run(root, "payload") == payload, generation
    for reader in (read_text, read_delayed):
        seen, rows = reader(root)
        assert seen == generation, (seen, generation)
        check_rows(seen, rows, live)


def changes(writer, seq, seed=None):
    if seed is not None:
        # Draw from the same ID pool in all writers. Keep each request
        # independent of scheduling, and never write and delete one ID twice.
        rng = random.Random(f"{seed}:{writer}:{seq}")
        keys = rng.sample(range(1024), rng.randrange(1, 65))
        split = rng.randrange(len(keys) + 1)
        docs = [shipment(f"parcel-{k}", seq, rng.randrange(64)) for k in keys[:split]]
        docs.append(shipment("hub", seq, writer))
        return batch(docs, f"{writer}:{seq}", [f"parcel-{k}" for k in keys[split:]])
    # Four rotating groups per writer, a moving marker and one contended ID.
    prefix = f"route-{writer}"
    docs = [shipment(f"{prefix}-{seq % 4}-{i}", seq, i) for i in range(24)]
    docs += [shipment(f"{prefix}-scan-{seq}", seq, writer),
             shipment("hub", seq, writer)]
    return batch(docs, f"{writer}:{seq}", [f"{prefix}-scan-{seq - 1}"])


def wave(pool, root, start, base, live, seed=None):
    # Hold the real lease until every worker has launched its first th process.
    roles = (*range(WRITERS), "compact", read_text, read_delayed)
    gate = Barrier(len(roles) + 1)

    def worker(role):
        events = []
        for i in range(1 if role == "compact" else BATCHES):
            first = gate if i == 0 else None
            before = monotonic_ns()
            if role in (read_text, read_delayed):
                gen, value = role(root, first)
            elif role == "compact":
                gen, value = run(root, "compact", gate=first)["generation"], None
            else:
                value = changes(role, start + i, seed)
                gen = run(root, COMMIT, value, gate=first)["generation"]
            events.append((before, monotonic_ns(), gen, role, value))
        return events

    with (root / "LOCK").open("r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        jobs = [pool.submit(worker, role) for role in roles]
        gate.wait(TIMEOUT)
    events = [event for job in jobs for event in job.result()]

    # Response order need not match publication order. A completed operation
    # still bounds every invocation that began strictly after its response.
    writes = {}
    reads = {}
    for before, _, gen, role, value in events:
        floor = max([base] + [g for _, end, g, _, _ in events if end < before])
        if role in (read_text, read_delayed):
            assert gen >= floor, (role.__name__, gen, floor)
            reads.setdefault(gen, []).append(value)
        else:
            assert gen > floor and gen not in writes, (role, gen, floor)
            writes[gen] = value

    # This bounded live set and all batches fit in one segment each.
    last = base + WRITERS * BATCHES + 1
    assert sorted(writes) == list(range(base + 1, last + 1)), sorted(writes)
    for gen in range(base, last + 1):
        if request := writes.get(gen):
            apply(live, request)
            payload = request["payload"]
        for rows in reads.pop(gen, []):
            check_rows(gen, rows, live)
    assert not reads, list(reads)
    verify(root, last, live, payload)
    return last, payload


def compete(root, rounds, random_seed=None):
    seed = batch([shipment(f"parcel-{i}", 0, i) for i in range(768)], "seed")
    live = {}
    apply(live, seed)
    gen = run(root, COMMIT, seed)["generation"]
    assert gen == 1
    with ThreadPoolExecutor(max_workers=WRITERS + 3) as pool:
        for i in range(rounds):
            gen, payload = wave(pool, root, i * BATCHES + 1, gen, live, random_seed)
            if (i + 1) % 10 == 0:
                print(f"Completed {i + 1} rounds through generation {gen}", flush=True)
    assert run(root, "compact") == dict(generation=gen + 1)
    verify(root, gen + 1, live, payload)
    assert run(root, "get", None, "hub") == live["hub"]
    assert set(root.glob("seg-*.th")) == {root / f"seg-{gen + 1}.th"}
    assert not list(root.glob(".txn-*"))
    print(f"Passed: {WRITERS} writers, {rounds * WRITERS * BATCHES} batches, "
          f"{rounds * 2 * BATCHES} concurrent reads, {rounds + 1} compactions, "
          f"{len(live)} live shipments, generation {gen + 1}", flush=True)


# Linux ptrace requests. Trace only a child which opts in before exec.
TRACEME, SYSCALL = 0, 24
ptrace = ctypes.CDLL(None, use_errno=True).ptrace


def crash(root, command, request, reached):
    """Stop at each syscall boundary until the filesystem shows the target."""
    def expired(*_):
        raise TimeoutError(f"{command}: missed crash point in {root.name}")

    with tempfile.TemporaryFile() as source:
        if request:
            source.write(json.dumps(request).encode())
            source.seek(0)
        pid = os.fork()
        if pid == 0:
            try:
                os.dup2(source.fileno(), 0)
                if ptrace(TRACEME, 0, 0, 0) != 0:
                    os.write(2, b"Child tracing denied; check ptrace permissions\n")
                    os._exit(125)
                os.execv(TH, [TH, command, root])
            finally:
                os._exit(126)

        previous = signal.signal(signal.SIGALRM, expired)
        signal.alarm(TIMEOUT)
        try:
            while True:
                _, status = os.waitpid(pid, 0)
                assert os.WIFSTOPPED(status) and os.WSTOPSIG(status) == signal.SIGTRAP, (
                    root.name, "unexpected child status before crash point", status)
                if reached():
                    os.kill(pid, signal.SIGKILL)
                    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == -signal.SIGKILL
                    return
                if ptrace(SYSCALL, pid, 0, 0) != 0:
                    raise OSError(ctypes.get_errno(), "ptrace syscall")
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)
            # Never signal a reaped PID, even if a timeout interrupted waitpid.
            try:
                child, status = os.waitpid(pid, os.WNOHANG)
                if not child or os.WIFSTOPPED(status):
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
            except ChildProcessError:
                pass


def interrupt_compaction(root, live):
    # Force exactly one competing commit between staging and installation.
    # The compactor must discard its old segment 3 and rebuild from the winner.
    winner = batch([shipment("retained", 3, 5), shipment("added", 3, 6)], "winner")
    current = root / "CURRENT"
    published = None

    def replaced():
        nonlocal published
        if published is None:
            if (root / ".txn-0" / "seg-3.th").exists():
                assert run(root, "gc-staging") == staging_report(busy=[0])
                assert run(root, COMMIT, winner) == dict(generation=3)
                published = current.read_bytes()
            return False
        return current.read_bytes() != published

    crash(root, "compact", None, replaced)
    apply(live, winner)


def staging_report(**slots):
    return {"removed": [], "busy": [], "unmarked": [], "skipped": [], "unrecognized": 0,
            "failed": [], "synced": True} | slots


def interrupt_staging(tmp):
    # Keep one large uncompressed column to force a multipart frame.
    doc = shipment("item", 1, 0)
    doc["tags"].append({"name": "route", "value": "r" * 70000})
    for point in ("mkdir", "empty", "marker", "unregistered", "prefix", "short", "directory",
                  "data", "complete", "cleanup", "unmarked"):
        staging_stop(tmp / f"stage-{point}", doc, point)
    print("Passed: live owner, interrupted staging, multipart writes and interrupted cleanup", flush=True)


def staging_stop(root, doc, point):
    assert run(root, COMMIT, batch([doc], "saved")) == {"generation": 1}
    current = (root / "CURRENT").read_bytes()
    stage = root / ".txn-0"
    marker = stage / "OWNER"
    output = stage / "seg-2.th"

    def reached():
        if point == "mkdir":
            return stage.exists()
        if not marker.exists():
            return False
        if point == "empty":
            return not marker.stat().st_size
        if point == "marker":
            return bool(marker.stat().st_size)
        if point in ("cleanup", "unmarked"):
            return output.exists()
        part = next(stage.glob(".seg-2.th.blood-tmp-*"), None)
        if part is None:
            return False
        size = part.stat().st_size
        if point == "unregistered":
            return size == 0
        if size < 12:
            return False
        with part.open("rb") as stream:
            start = 12 + struct.unpack_from("<I", stream.read(12), 8)[0]
        record = json.loads(marker.read_bytes().splitlines()[1].split(b" ", 1)[1])
        boundary = {"prefix": 12, "directory": start, "data": record["size"] - 4, "complete": record["size"]}
        return size == boundary["directory" if point == "short" else point]

    def collect_while_live():
        if not reached():
            return False
        if point not in ("mkdir", "empty"):
            assert run(root, "gc-staging") == staging_report(busy=[0]), point
        return True

    crash(root, "compact", None, collect_while_live)
    if point == "short":
        # Model a short write on the registered inode, between known boundaries.
        part = next(stage.glob(".seg-2.th.blood-tmp-*"))
        with part.open("r+b") as stream:
            stream.truncate(part.stat().st_size - 1)
    if point in ("cleanup", "unmarked"):
        crash(root, "gc-staging", None, lambda: not (marker if point == "unmarked" else output).exists())
    before = {p: p.read_bytes() for p in stage.iterdir()}
    if point in ("mkdir", "unmarked"):
        expected = staging_report(unmarked=[0])
    elif point in ("empty", "unregistered", "short"):
        expected = staging_report(skipped=[0])
    else:
        expected = staging_report(removed=[0])
    assert run(root, "gc-staging") == expected, point
    if expected["removed"]:
        assert not stage.exists() and run(root, "gc-staging") == staging_report()
    else:
        assert {p: p.read_bytes() for p in stage.iterdir()} == before
    assert (root / "CURRENT").read_bytes() == current
    assert run(root, "compact") == {"generation": 2}
    assert run(root, "verify")["generation"] == 2 and run(root, "payload") == "saved"
    assert run(root, "get", None, "item") == doc


def interrupt_maintenance(root):
    live = {}
    for i in range(8):
        request = batch([shipment(f"route-{i}-{j}", i, j) for j in range(40)], f"checkpoint:{i}")
        assert run(root, COMMIT, request) == {"generation": i + 1}
        apply(live, request)
    before = (root / "CURRENT").read_bytes()
    slots = [root / f".txn-{i}" for i in range(4)]
    for stage in slots:
        crash(root, "maintain-report", None, (stage / "seg-9.th").exists)
        assert (root / "CURRENT").read_bytes() == before

    # None of these names may authorize removal of the rest of the slot.
    alias = root / "alias"
    alias.hardlink_to(slots[0] / "seg-9.th")
    owner = root / "link"
    owner.hardlink_to(slots[1] / "OWNER")
    foreign = slots[2] / os.fsdecode(b"\xff")
    foreign.write_bytes(b"keep")
    unknown = root / os.fsdecode(b".txn-\xff")
    unknown.mkdir()
    preserved = [(p, p.read_bytes()) for slot in slots[:3] for p in slot.iterdir()]

    def concurrent():
        if not (root / ".txn-4" / "seg-9.th").exists():
            return False
        assert run(root, "gc-staging") == staging_report(
            removed=[3], busy=[4], skipped=[0, 1, 2], unrecognized=1)
        return True

    crash(root, "maintain", None, concurrent)
    assert all(p.read_bytes() == raw for p, raw in preserved)
    assert unknown.is_dir() and not slots[3].exists()
    alias.unlink()
    owner.unlink()
    foreign.unlink()
    unknown.rmdir()
    assert run(root, "gc-staging") == staging_report(removed=[0, 1, 2, 4])
    assert not list(root.glob(".txn-*")) and (root / "CURRENT").read_bytes() == before
    verify(root, 8, live, "checkpoint:7")
    assert run(root, "maintain-report") == {
        "status": "Published", "base_generation": 8, "selected": 8, "staged": 1, "generation": 9}
    verify(root, 9, live, "checkpoint:7")
    print("Passed: repeated interrupted maintenance, active owner, links and non-UTF-8 names", flush=True)


def interruptions(tmp):
    # Force a two-segment transaction with synthetic scan histories >16 MiB.
    docs = [shipment(f"load-{i}", 2, i) for i in range(68)]
    for doc in docs:
        doc["stored"] *= (256 * 1024 // len(doc["stored"])) + 1
    split = batch(docs, "new", ["obsolete"])
    first = tmp / "first"
    crash(first, COMMIT, split, (first / ".txn-0" / "seg-2.th").exists)
    assert not (first / "CURRENT").exists()
    assert run(first, "gc-staging") == staging_report(removed=[0])
    assert not (first / "CURRENT").exists() and not list(first.glob(".txn-*"))
    recovered = shipment("recovered", 1, 0)
    assert run(first, COMMIT, batch([recovered], "retry")) == {"generation": 1}
    verify(first, 1, {"recovered": recovered}, "retry")
    print("Passed: interrupted first publication, recovery and retry", flush=True)

    for point in ("staged", "partial", "published", "compact", "direct"):
        root = tmp / point
        live = {}
        for i, key in enumerate(("obsolete", "retained"), 1):
            seed = batch([shipment(key, i, i)], "old")
            assert run(root, COMMIT, seed) == dict(generation=i)
            apply(live, seed)
        current = root / "CURRENT"
        before = current.read_bytes()
        segment = root / "seg-3.th"
        stage = root / ".txn-0"
        gen, payload, removed = 2, "old", []
        if point == "staged":
            def paused(root=root, output=stage / segment.name):
                if not output.exists():
                    return False
                assert run(root, "gc-staging") == staging_report(busy=[0])
                return True

            crash(root, COMMIT, split, paused)
        elif point == "partial":
            crash(root, COMMIT, split, segment.exists)
            assert (stage / "seg-4.th").exists() and not (root / "seg-4.th").exists()
            removed = [3]
        elif point == "direct":
            crash(root, COMMIT, batch([shipment("pending", 3, 0)], "new"), segment.exists)
            removed = [3]
        elif point == "published":
            crash(root, COMMIT, split, lambda: current.read_bytes() != before)
            gen, payload = 4, "new"
            apply(live, split)
            for doc in (docs[0], docs[-1]):
                assert run(root, "get", None, doc["id"]) == doc, doc["id"]
        else:
            interrupt_compaction(root, live)
            gen, payload, removed = 4, "winner", [1, 2, 3]
        if gen == 2:
            assert current.read_bytes() == before
        staged = {p: p.read_bytes() for p in stage.glob("seg-*.th")}
        verify(root, gen, live, payload)
        manifest = current.read_bytes()
        assert run(root, "gc") == dict(generation=gen, removed=removed, skipped=[],
                                       failed=[], synced=True), point
        assert current.read_bytes() == manifest
        assert all(p.read_bytes() == data for p, data in staged.items())
        assert all(not (root / f"seg-{i}.th").exists() for i in removed)
        expected = staging_report(removed=[] if point == "direct" else [0])
        assert run(root, "gc-staging") == expected, point
        assert not stage.exists() and current.read_bytes() == manifest
        assert run(root, "gc-staging") == staging_report()
        follow = batch([shipment("recovered", 5, 1)], "next")
        assert run(root, COMMIT, follow) == dict(generation=gen + 1)
        apply(live, follow)
        verify(root, gen + 1, live, "next")
        print(f"Passed: SIGKILL {point}, recovered generation {gen}, GC removed {removed}", flush=True)


def interrupt_ordered(root):
    def row(i, status):
        return dict(id=f"{i:04}", text=[dict(name="body", value=f"dispatch {status}")],
                    stored="edited payload" if i == 0 and status == "delayed" else "")

    live = {}
    for gen, request in enumerate((
        batch([row(i, "scheduled") for i in range(4096)], "base"),
        batch([row(0, "delayed"), row(4096, "delayed")], "edit", ["4095"]),
    ), 1):
        assert run(root, COMMIT, request) == dict(generation=gen)
        apply(live, request)

    def check_ordered(gen):
        stats = run(root, "verify")
        assert (stats["generation"], stats["documents"]) == (gen, len(live)), stats
        assert run(root, "payload") == "edit"
        seen, rows = read_text(root)
        assert seen == gen
        check_rows(gen, rows, live)
        assert read_delayed(root) == (gen, {"0000", "4096"})
        assert run(root, "get", None, "0000")["stored"] == "edited payload"

    current = root / "CURRENT"
    before = current.read_bytes()
    output = root / "seg-3.th"
    assert struct.unpack_from("<I", (root / "seg-1.th").read_bytes(), 4)[0] & 0x01000000
    # Kill the first rewrite before publication, then its retry before retirement.
    for gen, stop, removed in ((2, output.exists, [3]),
                               (3, lambda: current.read_bytes() != before, [1, 2])):
        crash(root, "compact", None, stop)
        assert (current.read_bytes() == before) == (gen == 2)
        raw = output.read_bytes()
        assert struct.unpack_from("<I", raw, 4)[0] & 0x01000000
        assert run(root, "gc") == dict(generation=gen, removed=removed, skipped=[], failed=[], synced=True)
        assert all(not (root / f"seg-{i}.th").exists() for i in removed)
        assert run(root, "gc-staging") == staging_report(removed=[0])
        check_ordered(gen)

    # The first record is the replacement. Its CRC is checked lazily.
    # Keep both the format and the UTF-8 valid: only the checksum changes.
    assert raw.count(b"edited payload") == 1
    start = raw.index(b"edited payload")
    published = current.read_bytes()
    damaged = bytearray(raw)
    damaged[start] ^= 1
    output.write_bytes(damaged)
    assert read_delayed(root) == (3, {"0000", "4096"})
    assert run(root, "get", None, "4096")["id"] == "4096"
    run(root, "get", None, "0000", corrupt=True)
    for command in ("verify", "gc", "compact"):
        run(root, command, corrupt=True)
    assert output.read_bytes() == damaged and current.read_bytes() == published
    output.write_bytes(raw)
    assert run(root, "compact") == dict(generation=4)
    check_ordered(4)
    print("Passed: edited ordered base, interrupted compaction and record repair", flush=True)


def interrupt_small_commits(tmp):
    # Exercise both a generation gap and a full 24-frame compressed run.
    for point in ("inline", "spill", "after-spill", "full-spill", "after-full-spill"):
        root = tmp / point
        live = {}
        full = "full" in point
        stop_at_pack = point in ("spill", "full-spill")
        gen = 32 if full else 9 if point == "inline" else 10
        for i in range(1, gen + 1):
            seed = batch([] if i == 10 and not full else [shipment(f"old-{i}", i, i)], "old")
            assert run(root, COMMIT, seed) == dict(generation=i)
            apply(live, seed)
        current = root / "CURRENT"
        pack = root / "seg-9.th"
        assert not pack.exists()
        before = current.read_bytes()
        if full:
            assert int.from_bytes(before[4:8], "little") & 0xC0000 == 0xC0000
        change = batch([shipment("pending", gen, 0)], "new", ["old-9"])
        crash(root, COMMIT, change, pack.exists if stop_at_pack else lambda: current.read_bytes() != before)
        if stop_at_pack:
            assert current.read_bytes() == before
            verify(root, gen, live, "old")
            assert run(root, "gc")["removed"] == [9] and not pack.exists()
            assert run(root, COMMIT, change) == dict(generation=gen + 1)
        apply(live, change)
        verify(root, gen + 1, live, "new")
        assert not (root / f"seg-{gen + 1}.th").exists()
        assert run(root, "gc")["removed"] == []
        assert pack.exists() == (point != "inline")
        if point == "inline":
            assert int.from_bytes(current.read_bytes()[4:8], "little") & 0xC0000 == 0xC0000
        if point == "after-full-spill":
            # Even a lookup in a standalone segment must reject a damaged tail.
            packed, manifest = pack.read_bytes(), current.read_bytes()
            assert struct.unpack_from("<4sIQ", packed) == (b"THPK", 24, 9)
            damaged = bytearray(packed)
            damaged[-33] ^= 1  # Last frame byte before the pack digest.
            for path, bad in ((pack, damaged), (pack, packed[:-1]), (current, manifest[:-33])):
                path.write_bytes(bad)
                run(root, "get", None, "old-1", corrupt=True)
                for command in ("verify", "gc"):
                    run(root, command, corrupt=True)
                assert pack.read_bytes() == (bad if path == pack else packed)
                assert current.read_bytes() == (bad if path == current else manifest)
                path.write_bytes(packed if path == pack else manifest)
                verify(root, gen + 1, live, "new")
        print(f"Passed: SIGKILL {point}, verified generation {gen + 1}", flush=True)


def corruption(root):
    seed = batch([shipment(f"parcel-{i}", 1, i) for i in range(256)], "clean")
    live = {}
    apply(live, seed)
    assert run(root, COMMIT, seed) == dict(generation=1)
    current = root / "CURRENT"
    segment = root / "seg-1.th"
    # Retain a genuine orphan: a failed GC must leave it untouched.
    orphan = root / "seg-2.th"
    crash(root, COMMIT, batch([shipment("pending", 2, 1)], "new"), orphan.exists)
    saved = {p: p.read_bytes() for p in (current, segment, orphan)}
    raw = saved[segment]
    data = 12 + struct.unpack_from("<I", raw, 8)[0]
    stored, fst = struct.unpack_from("<II", raw, 20)
    assert data < data + stored < len(raw) - 4 - fst < len(raw) - 4
    for path, offset in ((current, -1), (segment, 12), (segment, data),
                         (segment, data + stored), (segment, -5)):
        damaged = bytearray(saved[path])
        damaged[offset] ^= 1
        path.write_bytes(damaged)
        for command in ("verify", "gc"):
            run(root, command, corrupt=True)
        if path == segment and offset == data + stored:
            run(root, "get", None, "parcel-0", corrupt=True)
        for p, original in saved.items():
            assert p.read_bytes() == (damaged if p == path else original), (path, offset, p)
        path.write_bytes(saved[path])
        verify(root, 1, live, "clean")
    assert run(root, "gc") == dict(generation=1, removed=[2], skipped=[], failed=[], synced=True)
    verify(root, 1, live, "clean")
    print("Passed: manifest, directory, postings, stored record and transducer corruption", flush=True)


if __name__ == "__main__":
    if not __debug__ or sys.platform != "linux":
        raise SystemExit("Requires Linux and Python assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("th", type=Path)
    parser.add_argument("--rounds", default=10, type=int)
    parser.add_argument("--seed", type=int, help="randomize shared replacements, deletions and resurrections")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    TH = args.th.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="tallyho-stress-") as directory:
        tmp = Path(directory)
        # Complete all fork/trace work before starting Python threads.
        interrupt_staging(tmp)
        interrupt_maintenance(tmp / "maintenance")
        interruptions(tmp)
        interrupt_ordered(tmp / "ordered")
        interrupt_small_commits(tmp)
        corruption(tmp / "damage")
        compete(tmp / "competition", args.rounds, args.seed)
