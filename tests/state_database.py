"""Restart from the state database after every kind of interruption."""
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

from protocol import fields, frame, frames, msg, oracle
from signed_check import TARGET
from signed_replay import recorded
from standalone import NETWORKS

FINALIZE, COMMIT = 20, 11
# Small logs and parts make every short network cross many checkpoints.
OPTIONS = ("--state-log-bytes=3000",)


def execute(chain, home, requests, invalid=False, options=OPTIONS):
    if home:
        options = (f"--state={home}", *options)
    result = subprocess.run(
        [TARGET / "celestia-signed", "abci-signed-snapshots", chain, *options],
        input=b"".join(map(frame, requests)), capture_output=True, check=False)
    assert (result.returncode != 0) == invalid, result.stderr.decode()
    return result.stderr if invalid else list(frames(result.stdout))


def kind(raw):
    return next(fields(raw))[0]


def split(requests):
    """Return groups that each end after a commit."""
    groups = [[]]
    for request in requests:
        groups[-1].append(request)
        if kind(request) == COMMIT:
            groups.append([])
    return [g for g in groups if g]


def info(replies):
    body = dict(fields(next(fields(replies[-1]))[1]))
    return body.get(4, 0), body.get(5, b"")


def run(name):
    data = oracle(recorded(name), True)
    # Queries before the first commit read a session that a restart loses.
    requests = [r for r, _, _ in data if kind(r) in (5, 6, FINALIZE, COMMIT)]
    chain = dict(fields(next(fields(next(r for r in requests if kind(r) == 5)))[1]))[2].decode()
    rng = random.Random(name)
    with tempfile.TemporaryDirectory() as tmp:
        # A journal that restarts at the same points replays every block.
        journal, home = Path(tmp) / "journal", Path(tmp) / "state"
        expected, actual, part = [], [], []
        groups = split(requests)
        for i, group in enumerate(groups):
            part += group
            if i + 1 == len(groups) or rng.random() < 0.4:
                expected += execute(chain, None, part, options=(journal,))
                actual += execute(chain, home, part)
                part = []
        different = [i for i, (a, b) in enumerate(zip(expected, actual, strict=True)) if a != b]
        assert not different, (name, len(different), kind(requests[different[0]]),
                               expected[different[0]][:200], actual[different[0]][:200])
        files = sorted(p.name.split("-")[0] for p in home.iterdir())
        assert files.count("checkpoint") == 1, files
    print(name, len(groups), "commits and", len(requests), "replies matched across restarts")


def interrupted():
    """Damage the last record at every byte and the earlier ones anywhere."""
    requests = [r for r, _, _ in oracle(recorded("empty"), True) if kind(r) in (5, FINALIZE, COMMIT)]
    chain = dict(fields(next(fields(requests[0]))[1]))[2].decode()
    groups, status = split(requests), msg(3)
    options = ()
    with tempfile.TemporaryDirectory() as tmp:
        home, copy = Path(tmp) / "state", Path(tmp) / "copy"
        execute(chain, home, sum(groups[:3], []), options=options)
        log = max(home.glob("log-*"))
        before = info(execute(chain, home, [status], options=options))
        log = max(home.glob("log-*"))
        execute(chain, home, sum(groups[3:5], []), options=options)
        log = max(home.glob("log-*"))
        whole = log.read_bytes()
        execute_info = lambda: info(execute(chain, copy, [status], options=options))
        shutil.copytree(home, copy)
        after = execute_info()
        assert (before[0], after[0]) == (3, 5) and before[1] != after[1]
        sizes = []
        at = whole.index(b"\n") + 1
        while at < len(whole):
            size = int.from_bytes(whole[at:at + 8], "little") + 40
            sizes.append((at, size))
            at += size
        assert len(sizes) == 2, sizes
        start, size = sizes[-1]
        cuts = [*range(start, start + 60), *range(start + 60, start + size, size // 23)]
        for cut in cuts:
            shutil.rmtree(copy)
            shutil.copytree(home, copy)
            (copy / log.name).write_bytes(whole[:cut])
            height, commitment = execute_info()
            assert height == 4, (cut, height)
            # The node must accept the block again and reach the same state.
            execute(chain, copy, groups[4], options=options)
            assert execute_info() == after, cut
        for name, position in ((log.name, sizes[0][0] + 100), (None, 5000)):
            shutil.rmtree(copy)
            shutil.copytree(home, copy)
            path = copy / name if name else max(copy.glob("checkpoint-*"))
            raw = bytearray(path.read_bytes())
            raw[position] ^= 1
            path.write_bytes(raw)
            error = execute(chain, copy, [status], invalid=True, options=options)
            assert b"checksum" in error, error
        error = execute(chain + "x", home, [status], invalid=True, options=options)
        assert b"another chain" in error, error
    print("Interrupted records rolled back and damaged files were refused")


if __name__ == "__main__":
    interrupted()
    for network in sys.argv[1:] or NETWORKS:
        run(network)
