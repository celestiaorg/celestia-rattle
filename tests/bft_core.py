"""The consensus core: scenarios for one node, and networks with faults."""

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import run

from commit_vectors import exe

# A number on the command line multiplies the seeds.
SCALE = int(sys.argv[1]) if len(sys.argv) > 1 else 1
NETWORKS = {
    "quiet": "height=10 extensions=4",
    "slow": "delay=700 height=5",
    "large blocks": "payload=300000 height=4 drops=10 calm=5",
    "lost messages": "drops=40 calm=10 height=6",
    "partition": "partition=1 calm=20 height=6 extensions=2",
    "delayed precommit": "precommit=400 drops=10 calm=5 height=6",
    "equivocator": "liar=1 height=12 extensions=3",
    "equivocator and partition": "liar=1 partition=1 drops=20 calm=15 height=8",
    "seven nodes": "nodes=7 liar=1 drops=20 delay=300 calm=10",
    "random crashes": "chaos=1 drops=10 calm=15 height=8",
    "random crashes and extensions": "chaos=1 calm=15 extensions=2 precommit=300",
    # With an equivocator and many crashes at once, the votes and blocks of
    # peers must be in the log, else a height can stop.
    "crashes and equivocator": "chaos=1 liar=1 log=1 calm=15 extensions=3",
}
CRASHES = {
    "each operation": "height=3",
    "with extensions": "height=3 extensions=2 precommit=300 payload=100000",
    "and again in the recovery": "height=3 again=1 extensions=2",
    "with an equivocator": "height=3 liar=1 log=1",
}


def bft(*args):
    reply = run([exe, "bft", *map(str, args)], capture_output=True, text=True)
    assert reply.returncode == 0, (args, reply.stderr[:2000])
    return reply.stdout


def network(job):
    seed, plan, root = job
    return bft("sim", root, f"seed={seed}", *plan.split())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir="/dev/shm" if Path("/dev/shm").is_dir() else None) as root:
        print(bft("scenarios", root).count("ok "), "scenarios passed")
        with ThreadPoolExecutor(4) as pool:
            for i, (name, plan) in enumerate(NETWORKS.items()):
                jobs = [(1000 * i + s, plan, root) for s in range(20 * SCALE)]
                replies = list(pool.map(network, jobs))
                if "liar=1" in plan and "height=12" in plan:
                    assert all(" evidence 0 " not in r for r in replies), "no evidence"
                print(f"{len(replies)} networks passed: {name}")
            assert network((1, "chaos=1 calm=5", root)) == network(
                (1, "chaos=1 calm=5", root)
            ), "a run must repeat"
            for name, plan in CRASHES.items():
                jobs = [
                    (s, f"{plan} every=4 offset={o}", root)
                    for s in range(1, SCALE + 1)
                    for o in range(4)
                ]
                count = sum(int(r.split()[0]) for r in pool.map(network, jobs))
                print(f"{count} crashes recovered: {name}")
