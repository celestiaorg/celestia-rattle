"""Read-only signed journal export before and after snapshot state sync."""

import subprocess
import tempfile
from pathlib import Path

from commit_vectors import exe
from protocol import fields, frame, msg, num, oracle
from signed_replay import ROOT
from snapshots import serve


def expect_failure(*args):
    result = subprocess.run(
        [exe, "export", *args], input=b"", capture_output=True, check=False
    )
    assert result.returncode == 2 and not result.stdout and result.stderr
    return result.stderr


def run(tmp):
    records = [
        (q, a)
        for q, a, _ in oracle((ROOT / "empty" / "abci.rec").read_bytes(), True)
        if next(fields(q))[0] in (5, 11, 20)
    ]
    chain = dict(fields(next(fields(records[0][0]))[1]))[2]
    initial = records[:11]
    data = b"".join(frame(q) for q, _ in records)
    genesis = b"".join(frame(q) for q, _ in initial)
    early = subprocess.check_output(["target/oracle", "--export"], input=genesis)
    latest = subprocess.check_output(["target/oracle", "--export"], input=data)
    assert (
        subprocess.check_output([exe, "export"], input=genesis + frame(records[11][0]))
        == early
    )
    journal = tmp / "journal"
    expect_failure("latest", journal)
    assert not journal.exists()
    subprocess.check_output([exe, "abci-signed", journal], input=data)
    original = journal.read_bytes()
    assert subprocess.check_output([exe, "export", "latest", journal]) == latest
    assert subprocess.check_output([exe, "export", "5", journal]) == early
    for height in ["0", "21", "bad"]:
        expect_failure(height, journal)
    assert journal.read_bytes() == original
    journal.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    assert b"checksum" in expect_failure("latest", journal)

    sync = tmp / "sync"
    snap = serve(
        chain, [q for q, _ in initial] + [msg(12), msg(14, num(1, 5) + num(2, 3))]
    )
    meta, chunk = [dict(fields(next(fields(reply))[1]))[1] for reply in snap[-2:]]
    root = dict(fields(next(fields(initial[-2][1]))[1]))[5]
    serve(
        chain,
        [msg(13, msg(1, meta) + msg(2, root)), msg(15, msg(2, chunk))]
        + [q for q, _ in records[11:]],
        sync,
    )
    expect_failure("latest", sync)
    expect_failure("latest", sync, "wrong-chain")
    expect_failure("4", sync, chain)
    assert subprocess.check_output([exe, "export", "5", sync, chain]) == early
    assert subprocess.check_output([exe, "export", "latest", sync, chain]) == latest
    print("Export matched both signed and restored journals at heights 5 and 20")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
