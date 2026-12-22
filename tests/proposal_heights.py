"""The proposal header, CheckTx and FinalizeBlock have independent heights."""

from proposal_limits import process
from protocol import fields, frame, msg, num, oracle
from signed_check import execute, sign, send
from signed_redelegation import history
from signed_scenario import compare


def run(net):
    init, first, commit, second = history(net)[:4]
    chain = dict(fields(next(fields(init))[1]))[2]

    def scenario(a, b, keys, tx, legacy):
        nonlocal raw
        raw = sign(
            keys[0],
            a,
            seq=0,
            account=2,
            chain=chain,
            timeout=5,
            messages=[send(a, b, 1)],
            fee_amount=10000,
        )
        return [[]], [], lambda h: []

    raw = None
    init = compare(net, scenario)[0][0]
    probes = []
    for h in (1, 4, 5, 6, 99999, 2**63 - 1, 2):
        probes.extend(
            [
                msg(16, num(1, 1000000) + msg(2, raw) + num(5, h)),
                process([raw], num(5, h)),
            ]
        )
    qs = [
        init,
        *probes,
        first,
        commit,
        *probes,
        msg(8, msg(1, raw)),
        msg(20, msg(1, raw) + next(fields(second))[1]),
        commit,
        msg(3),
    ]
    expected = [next(fields(r)) for q, r, d in oracle(b"".join(map(frame, qs)))]
    actual = execute(qs)
    diff = [
        (i, a[0], len(a[1]), len(b[1]))
        for i, (a, b) in enumerate(zip(expected, actual, strict=True))
        if a != b
    ]
    print(net, len(qs), diff)
    assert not diff


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
