"""Run the native auto-merge probe with worker creation denied on Linux."""

import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile


def deny_workers():
    resource.setrlimit(resource.RLIMIT_NPROC, (1, 1))


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: auto_merges.py PROBE")
    if sys.platform != "linux" or os.getuid() == 0 or os.geteuid() == 0:
        raise SystemExit("run as an unprivileged user on Linux")
    probe = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="tallyho-auto-") as root:
        # Keep this launcher single-threaded. Only the child lowers its limit.
        result = subprocess.run(
            [probe],
            cwd=root,
            env={**os.environ, "BLOOD_THREADS": "4"},
            preexec_fn=deny_workers,
            timeout=30,
            check=True,
            stdout=subprocess.PIPE,
        )
        if result.stdout != b"inline auto merges passed\n":
            raise SystemExit("missing confirmation from the inline auto-merge probe")
    print("inline auto merges passed")


if __name__ == "__main__":
    main()
