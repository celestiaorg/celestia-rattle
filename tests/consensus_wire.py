"""ABCI nested message merging and canonical consensus store encoding."""

from protocol import fields, frame, msg, num, oracle
from signed_redelegation import history
from signed_check import execute


def variants(init):
    req = dict(fields(next(fields(init))[1]))
    cp = dict(fields(req[3]))
    other = msg(2, req[2]) + msg(5, req[5]) + num(6, req[6])
    stamp = msg(1, req[1])

    def altered(k, value):
        return b"".join(msg(i, value if k == i else v) for i, v in cp.items())

    for k, v in cp.items():
        yield f"unknown {k}", msg(5, stamp + msg(3, altered(k, v + num(10, 1))) + other)
        yield f"merge {k}", msg(5, stamp + msg(3, req[3] + msg(k)) + other)
    for name, value in [
        ("unknown", req[3] + msg(6, b"unknown")),
        ("abci", req[3] + msg(5, num(1, 0))),
        ("duration", req[3] + msg(2, msg(2, num(2, 2**32)))),
        ("validator", req[3] + msg(3, msg(1, b"ed25519") + msg(1))),
        ("block", req[3] + msg(1, num(2, 0))),
    ]:
        yield name, msg(5, stamp + msg(3, value) + other)
    yield "split", msg(5, stamp + msg(3, req[3]) + msg(3, msg(2, num(3, 1000))) + other)
    yield "time", msg(5, stamp + msg(1, num(2, 0)) + msg(3, req[3]) + other)


def run(net):
    init, first, commit, second = history(net)[:4]
    errors = []
    for name, request in variants(init):
        qs = [
            request,
            first,
            commit,
            second,
            commit,
            msg(6, msg(2, b"/cosmos.consensus.v1.Query/Params")),
            msg(3),
        ]
        expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, qs)))]
        got = execute(qs)
        if expected != got:
            errors.append(name)
    print(net, errors)
    assert not errors


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
