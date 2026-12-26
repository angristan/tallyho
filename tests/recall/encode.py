"""Optional local LiteRT bridge for the native recall benchmark. Reads JSON on stdin."""

import argparse
import hashlib
import json
import math
import struct
import sys
import tempfile
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("dispatch", type=Path)
    parser.add_argument("--single-title", action="store_true",
                        help="session control: the body already begins with the title")
    args = parser.parse_args()
    with args.checkpoint.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != "048e219d702d23cf19cb9a75e7595e61e320bc61a3919e0cbf1a30dfb5cc64f4":
        parser.error("expected the pinned EmbeddingGemma 2 Intel PTL text checkpoint")
    data = json.load(sys.stdin)
    if not (1 <= len(data["documents"]) <= 10000 and 1 <= len(data["queries"]) <= 2048):
        parser.error("invalid collection size")
    if args.single_title and any(not d["body"].startswith(d["title"] + "\n") for d in data["documents"]):
        parser.error("--single-title requires a repeated title on every document")
    from litert_lm import Backend, EmbeddingEngine
    from litert_lm.embedding_engine import EmbeddingOptions, InputOverflowStrategy

    options = EmbeddingOptions(normalize=True, input_overflow_strategy=InputOverflowStrategy.CHUNK_AND_AVERAGE)
    data["model"] = "eg2-ptl-" + digest[:16] + "/search-v1"
    if args.single_title:
        data["model"] += "/single-title"
    data["dimensions"] = 768
    query = "task: search result | query: "
    # Titles are part of the same searchable text as the lexical and LSA inputs.
    document = "title: none | text: "

    def vector(response):
        v = response.embedding
        if len(v) != 768 or not 0.99 < math.hypot(*v) < 1.01:
            raise ValueError("invalid embedding")
        return struct.pack("<768f", *v).hex()

    start = time.monotonic_ns()
    with tempfile.TemporaryDirectory() as cache, EmbeddingEngine(
        str(args.checkpoint), backend=Backend.NPU(litert_dispatch_lib_dir=str(args.dispatch)), cache_dir=cache
    ) as engine:
        vector(engine.compute_embedding(query + "warmup", options=options))
        ready = time.monotonic_ns()
        for i in range(0, len(data["documents"]), 8):
            rows = data["documents"][i:i + 8]
            texts = [document + ("" if args.single_title else d["title"] + "\n") + d["body"] for d in rows]
            results = engine.compute_embedding_batch(texts, options=options)
            for row, item in zip(rows, results, strict=True):
                row["vector"] = vector(item)
        done = time.monotonic_ns()
        for row in data["queries"]:
            before = time.monotonic_ns()
            item = engine.compute_embedding(query + row["text"], options=options)
            row["encode_ns"] = time.monotonic_ns() - before
            row["vector"] = vector(item)
    data["startup_ns"] = ready - start
    data["documents_ns"] = done - ready
    json.dump(data, sys.stdout, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
