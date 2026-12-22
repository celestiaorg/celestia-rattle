"""Compare SDK header heights and multistore versions across ABCI retries."""

from pathlib import Path
from tempfile import TemporaryDirectory

from mint_time import at
from protocol import fields, frame, msg, num, oracle
from signed_check import execute, sign, send
from signed_scenario import compare
from signed_redelegation import history


def height(request, h):
    block = next(fields(request))[1]
    old = num(5, dict(fields(block))[5])
    return msg(20, block.replace(old, num(5, h), 1))


def run(net):
    init, first, commit, second, _, third, _, fourth = history(net)[:8]
    info = msg(3)
    bad = at(second, 1, 0)
    cases = [
        [first, commit, info],
        [init, init, first, commit, info],
        [init, first, commit, init, info],
        [init, third, commit, info, fourth, commit, info],
        [init, height(first, 0), commit, info, second, commit, info],
        [init, first, commit, first, commit, info],
        [init, first, commit, height(second, 12345), commit, info],
        [init, first, commit, third, commit, info, fourth, commit, info],
        [init, first, commit, bad, commit, third, commit, info, fourth, commit, info],
    ]
    total = 0
    for i, requests in enumerate(cases):
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "app"
            actual = execute(requests, path)
            for j, (a, b) in enumerate(zip(actual, expected, strict=True)):
                assert a == b, (net, i, j, a[0], b[0], a[1][:90], b[1][:90])
            assert execute([info], path) == expected[-1:], (net, i, "restart")
        total += len(requests)
    print(net, total, "ABCI replies and", len(cases), "journal restarts")


def run_tx(net):
    def scenario(a, b, keys, tx, legacy):
        nonlocal signer
        signer = (keys[0], a, b)
        return [[]], [], lambda h: []

    signer = None
    records = compare(net, scenario)
    init = records[0][0]
    chain = dict(fields(next(fields(init))[1]))[2]
    _, first, commit, second, _, third = history(net)[:6]
    key, a, b = signer
    tx = sign(
        key,
        a,
        seq=0,
        account=2,
        chain=chain,
        timeout=5,
        messages=[send(a, b, 1)],
        fee_amount=10000,
    )
    requests = [
        init,
        first,
        commit,
        height(second, 10),
        commit,
        msg(8, msg(1, tx)),
        msg(20, msg(1, tx) + next(fields(height(third, 11)))[1]),
        commit,
        msg(3),
    ]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))]
    actual = execute(requests)
    assert actual == expected
    assert dict(fields(actual[5][1]))[1] == 30
    assert dict(fields(dict(fields(actual[6][1]))[2]))[1] == 30
    assert dict(fields(actual[-1][1]))[4] == 3
    print(net, "timeout checks at headers 10 and 11, store version 3")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        run_tx(net)
