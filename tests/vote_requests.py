"""Compare unsupported vote extensions and subsequent block commitments."""

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history
from tempfile import TemporaryDirectory
from pathlib import Path


def variants():
    yield msg(18)
    yield msg(19)
    yield msg(18, msg(3) + msg(4) + msg(5) + msg(6))
    for n in (0, 1, 2, 3, 4, 2**31, 2**63, 2**64 - 1):
        val = msg(1, bytes(range(20))) + num(3, n)
        stamp = num(1, n % 253402300800) + num(2, n % 1000000000)
        head = msg(1, b"\0\xff") + msg(1, bytes(range(32)))
        vote = msg(1, val) + num(3, n)
        commit = num(1, n) + msg(2, vote) + msg(2, num(3, n))
        evidence = num(1, n) + msg(2, val) + num(3, n) + msg(4, stamp) + num(5, n)
        payload = (
            head
            + num(2, n)
            + msg(3, stamp)
            + msg(4, b"")
            + msg(4, b"\0\xff")
            + msg(5, commit)
            + msg(6, evidence)
            + msg(7, b"a")
            + msg(8, b"b")
        )
        yield msg(18, payload)
        yield msg(18, payload + msg(3, num(2, 4)) + msg(5, msg(2, vote)) + msg(6))
        yield msg(
            19, head + msg(2, bytes(range(20))) + num(3, n) + msg(4, bytes(range(256)))
        )


def run(net):
    init, first, commit, second = history(net)[:4]
    calls = list(variants())
    requests = [init, *calls, first, *calls, commit, *calls, second, commit, msg(3)]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))]
    with TemporaryDirectory() as d:
        path = Path(d) / "journal"
        actual = execute(requests, path)
        for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, i, x[1][:350], y[1][:350])
        assert sum(tag == 1 for tag, _ in actual) == 3 * len(calls)
        assert execute([msg(3)], path) == expected[-1:]
    print(net, len(calls) * 3, "vote extension exceptions and journal recovery matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
