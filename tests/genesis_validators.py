"""InitChain compares the validators of the request with the genesis result."""

from protocol import fields, msg, num
import go_vectors
from signed_redelegation import history


def run(net, version):
    records = history(net)
    init = [*fields(next(fields(records[0]))[1])]
    reply = [*fields(next(fields(records_reply(records[0], version)))[1])]
    own = [v for k, v in reply if k == 2]
    assert len(own) == 1
    d = dict(fields(own[0]))
    key, power = d[1], d[2]
    cases = [
        [msg(1, key) + num(2, power + 1)],
        [msg(1, msg(1, bytes(32))) + num(2, power)],
        [msg(1, msg(2, bytes(33))) + num(2, power)],
        [msg(1, key)],
        [num(2, power)],
        [b""],
        own * 2,
        [*own, msg(1, msg(1, bytes(32))) + num(2, power)],
        [num(2, power) + msg(1, key)],
    ]
    requests = []
    # A failed InitChain leaves nothing behind.
    for updates in cases:
        parts = [
            msg(k, v) if isinstance(v, bytes) else num(k, v) for k, v in init if k != 4
        ]
        request = msg(5, b"".join(parts[:3]) + b"".join(msg(4, u) for u in updates))
        request = msg(5, next(fields(request))[1] + b"".join(parts[3:]))
        requests.append(request)
    go_vectors.check("genesis-validators", version, requests)


def records_reply(request, version):
    from commit_vectors import check_output, exe
    from protocol import frame, frames

    return next(frames(check_output([exe, "abci-signed"], input=frame(request))))


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10)):
        run(net, version)
