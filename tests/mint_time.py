"""Reject decreasing block timestamps and retry the same height."""

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history


def at(request, sec, nanos):
    _, block = next(fields(request))
    old = msg(6, dict(fields(block))[6])
    new = msg(6, num(1, sec) + (num(2, nanos) if nanos else b""))
    return msg(20, block.replace(old, new, 1))


def run(net):
    init, first, commit, second = history(net)[:4]
    sec = dict(fields(dict(fields(next(fields(first))[1]))[6]))[1] + 5
    for ns in (0, 1, 120000000, 123456789):
        last = at(first, sec, ns)
        bad = at(second, sec - (ns == 0), (ns - 1) % 10**9)
        retry = at(second, sec, ns)
        requests = [init, last, commit, bad, commit, retry, commit]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)
        for i, (a, b) in enumerate(zip(actual, expected, strict=True)):
            assert a == b, (net, ns, i, a[0], b[0], a[1][:130], b[1][:130])
        assert [k for k, _ in expected] == [6, 21, 12, 1, 1, 21, 12]
    print(net, "four one-nanosecond regressions and equal-time retries matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
