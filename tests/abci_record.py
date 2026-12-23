"""Replay signed Rattle traffic through celestia-rs's ABCI record reader."""

from pathlib import Path
from struct import pack
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from commit_vectors import exe
from protocol import fields, frame, frames, msg, oracle
from standalone import NETWORKS, ROOT, tcp_replies


def compare(raw):
    result = check_output(["./celestia", "abci-exchanges"], input=raw)
    assert result == check_output(["target/oracle", "--exchanges"], input=raw)


def pairing():
    def record(conn, direction, raw):
        return pack("<IBI", conn, direction, len(raw)) + raw

    data = record(1, 0, msg(3)) + record(2, 0, msg(8)) + record(1, 0, msg(20))
    data += record(2, 1, msg(9, msg(3, bytes([255]))))
    data += record(1, 1, msg(1, msg(1, bytes([255]))))
    data += record(1, 1, msg(21, msg(2, msg(4, bytes([255])))))
    data += record(2, 0, msg(3))
    compare(data)
    for invalid in (data[:-1], data + b"x", record(2, 2, b""), record(3, 1, msg(4))):
        bad = run(
            ["./celestia", "abci-exchanges"],
            input=invalid,
            capture_output=True,
            check=False,
        )
        assert bad.returncode and not bad.stdout
    req = record(42, 0, msg(1, msg(1, b"hello")))
    good = record(42, 1, msg(2, msg(1, b"hello")))
    other = record(42, 1, msg(2, msg(1, b"world")))
    for mode in ("check-recording", "check-recording-archive"):
        cmd = [exe, mode]
        assert check_output(cmd, input=req + good).startswith(b"1 exchanges matched")
        for invalid in (b"", req, req + good + req, req + good + req + other):
            failed = run(cmd, input=invalid, capture_output=True, check=False)
            assert failed.returncode == 2 and not failed.stdout
            if invalid.endswith(other):
                assert b"exchange 2 connection 42 request 1" in failed.stderr
    for net in NETWORKS:
        compare((ROOT / net / "abci.rec").read_bytes())
        print(net, "paired records matched")


def check(net, tcp):
    records = oracle((ROOT / net / "abci.rec").read_bytes(), True)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "abci.rec"
        flag = f"--record={path}"
        if tcp:
            replies = list(
                tcp_replies(records, ("abci-signed-tcp", flag), restart=False)
            )
        else:
            raw = b"".join(frame(q) for q, _, _ in records)
            replies = list(
                frames(check_output([exe, "abci-signed-latest", flag], input=raw))
            )
        expected = bytearray()
        connections = {}
        for (q, want, _), got in zip(records, replies, strict=True):
            assert got == want
            tag = next(fields(q))[0]
            role = tag if tcp and tag in (3, 6, 8) else 0
            conn = connections.setdefault(role, len(connections))
            for direction, data in enumerate((q, got)):
                expected.extend(pack("<IBI", conn, direction, len(data)))
                expected.extend(data)
        assert path.read_bytes() == expected
        assert path.stat().st_mode & 0o777 == 0o600
        compare(bytes(expected))
        matched = check_output([exe, "check-recording"], input=expected)
        assert matched.startswith(f"{len(records)} exchanges matched".encode())
        replay = oracle(bytes(expected), True)
        assert replay == records
        failed = run(
            [exe, "abci-signed", flag], input=b"", capture_output=True, check=False
        )
        assert failed.returncode == 2 and path.read_bytes() == expected
        print(
            net, len(records), "exchanges on", len(connections), "connections matched"
        )


if __name__ == "__main__":
    pairing()
    for tcp in (False, True):
        for net in ("blob", "v9-staking"):
            check(net, tcp)
