"""Run every executable test script in parallel and print the failures.

Usage: run_all.py [JOBS] [SHARD/SHARDS]
"""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGS = HERE.parent / "target/test-logs"
SECONDS = 900
FIXTURES = Path(os.environ.get("CELESTIA_RS", "../celestia-rs")) / "conformance/fixtures"
# CI runs these on their own: they need more time or a quiet machine.
ALONE = {"byzantine", "full_blocks"}
ARGUMENTS = {"test_state": [str(FIXTURES / "devnet")]}


def tests():
    """Every script, except those that only help others.

    A helper is imported by another script and has no main block. A generator
    writes source files.
    """
    texts = {p: p.read_text() for p in sorted(HERE.glob("*.py")) if p.stem != Path(__file__).stem}
    lines = [line for text in texts.values() for line in text.splitlines()]
    imported = {name for line in lines if re.match(r"\s*(from|import)\s", line)
                for name in re.findall(r"\w+", re.sub(r"^\s*(from\s+\S+).*", r"\1", line))}
    return [p for p, text in texts.items()
            if ("__main__" in text or p.stem not in imported)
            and not p.name.startswith("generate_") and p.stem not in ALONE]


def run(path):
    start = time.time()
    with open(LOGS / f"{path.stem}.log", "wb") as log:
        try:
            code = subprocess.run(
                [sys.executable, str(path), *ARGUMENTS.get(path.stem, [])],
                cwd=HERE.parent, stdin=subprocess.DEVNULL, stdout=log,
                stderr=subprocess.STDOUT, timeout=SECONDS, check=False).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    return path.stem, code, time.time() - start


if __name__ == "__main__":
    jobs = int(sys.argv[1]) if len(sys.argv) > 1 else os.cpu_count()
    shard, shards = map(int, sys.argv[2].split("/")) if len(sys.argv) > 2 else (1, 1)
    scripts = tests()[shard - 1::shards]
    LOGS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(jobs) as pool:
        results = list(pool.map(run, scripts))
    failed = [r for r in results if r[1] != 0]
    for name, code, seconds in failed:
        text = (LOGS / f"{name}.log").read_text(errors="replace")
        print(f"FAILED {name} ({code}, {seconds:.0f} s)\n{text[-2000:]}\n")
    slow = sorted(results, key=lambda r: -r[2])[:5]
    print("slowest:", ", ".join(f"{n} {s:.0f} s" for n, _, s in slow))
    print(f"{len(results) - len(failed)} of {len(results)} scripts passed")
    sys.exit(bool(failed))
