"""Unknown validators in decided votes and ABCI misbehavior reports."""

from protocol import fields, frame, msg, num, oracle
from signed_redelegation import history
from signed_check import execute


def run(net):
    start = history(net)
    body = next(fields(start[3]))[1]
    base = b"".join(
        msg(k, v) if isinstance(v, bytes) else num(k, v)
        for k, v in fields(body)
        if k != 2
    )
    reports = []
    for addr, p in [(None, 0), (b"", 0), (b"wrong", 0), (b"wrong", 1), (b"1" * 20, 3)]:
        val = msg(1, addr or b"") + num(3, p)
        vote = b"" if addr is None else msg(1, val)
        reports.append(msg(2, msg(2, vote + num(3, 2))))
        reports.append(
            msg(3, num(1, 1) + (msg(2, val) if addr is not None else b"") + num(3, 1))
        )
    for i, r in enumerate(reports):
        qs = start[:3] + [msg(20, r + base), msg(11), msg(3)]
        actual = execute(qs)
        expected = [next(fields(a)) for _, a, _ in oracle(b"".join(map(frame, qs)))]
        assert expected[3][0] == (21 if net == "empty" and i % 2 else 1)
        assert expected == actual, (net, i, expected[3][1][:50], actual[3][1][:50])
    print(net, len(reports), "validator reports")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
