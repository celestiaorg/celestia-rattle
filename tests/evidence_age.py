"""ABCI evidence expires only after both height and duration bounds."""

from protocol import fields, frame, msg, num, oracle
from signed_redelegation import history
from signed_check import execute


def number(k, n):
    return num(k, n % (2**64))


def run(net):
    init, first, commit, second = history(net)[:4]
    genesis = dict(fields(next(fields(init))[1]))
    cp = dict(fields(genesis[3]))
    raw = next(fields(second))[1]
    header = dict(fields(raw))
    val = dict(fields(dict(fields(header[2]))[2]))[1]
    stamp = dict(fields(header[6]))

    def check(h, sec, nano, blocks, seconds, nanos=0):
        age = num(1, blocks) + msg(2, num(1, seconds) + num(2, nanos)) + num(3, 1048576)
        params = b"".join(msg(i, age if i == 2 else v) for i, v in cp.items())
        request = msg(
            5,
            msg(1, genesis[1])
            + msg(2, genesis[2])
            + msg(3, params)
            + msg(5, genesis[5])
            + num(6, genesis[6]),
        )
        report = (
            num(1, 1)
            + msg(2, val)
            + number(3, h)
            + msg(4, number(1, sec) + number(2, nano))
            + num(5, dict(fields(val))[3])
        )
        qs = [request, first, commit, msg(20, raw + msg(3, report)), commit, msg(3)]
        expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, qs)))]
        actual = execute(qs)
        assert expected[3][0] == 21, expected[3][1][:70]
        return actual == expected

    s, n = stamp[1], stamp.get(2, 0)
    cases = [
        (1, s - 1, n - 1, 0, 1),
        (1, s - 1, n, 0, 1),
        (1, s - 1, n + 1, 0, 1),
        (1, s - 1, n - 1, 1, 1),
        (-1, s - 2, n, 1, 1),
        (1, -62135596800, 0, 0, *divmod(2**63 - 1, 10**9)),
    ]
    bad = [i for i, c in enumerate(cases) if not check(*c)]
    print(net, len(cases), bad)
    assert not bad


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
