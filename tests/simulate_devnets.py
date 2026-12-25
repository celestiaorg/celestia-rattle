"""Probe both simulation endpoints before each recorded transaction and check the next commit."""

import sys
from subprocess import check_output
from protocol import fields, frame, frames, msg, oracle
from signed_replay import recorded
from standalone import TARGET, NETWORKS, values


def queries(tx):
    yield msg(6, msg(1, msg(2, tx)) + msg(2, b"/cosmos.tx.v1beta1.Service/Simulate"))
    yield msg(6, msg(1, tx) + msg(2, b"/app/simulate"))


def run(net):
    records = oracle(recorded(net), True)
    stream = []
    original = {}
    height = 0
    count = 0
    for req, reply, _ in records:
        tag, body = next(fields(req))
        if tag == 20 and height:
            for tx in values(body, 1):
                stream.extend(queries(tx))
                count += 1
        if tag in (5, 20, 11):
            original[len(stream)] = reply
            stream.append(req)
        if tag == 11:
            height += 1
    if not count:
        return 0
    data = b"".join(map(frame, stream))
    actual = frames(
        check_output([TARGET / "celestia-signed", "abci-signed-latest"], input=data)
    )
    success = 0
    for i, ((request, expected, _), got) in enumerate(
        zip(oracle(data), actual, strict=True)
    ):
        if i in original:
            assert expected == original[i], (
                net,
                i,
                "simulation changed reference state",
            )
        else:
            tag, result = next(fields(got))
            assert tag == 7, (net, i, got[:100])
            success += not dict(fields(result)).get(1, 0)
        if expected != got:
            offset = next(
                (j for j, (a, b) in enumerate(zip(expected, got)) if a != b),
                min(len(expected), len(got)),
            )
            raise AssertionError(
                (
                    net,
                    i,
                    next(fields(request))[0],
                    offset,
                    expected[offset : offset + 95],
                    got[offset : offset + 95],
                )
            )
    print(
        net, count * 2, "simulations", success, "successes", height, "unchanged commits"
    )
    return count * 2


if __name__ == "__main__":
    total = sum(run(net) for net in sys.argv[1:] or NETWORKS)
    print(total, "simulation replies matched")
