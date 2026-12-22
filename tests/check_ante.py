"""Compare the live CheckTx and ReCheckTx stack on every distinct ante vector."""

from proposal_ante import transactions
from protocol import fields, frame, msg, num, oracle
from signed_check import execute, sign
from signed_redelegation import history
from signed_scenario import compare
from test_bank import send


def run(net, items, mode):
    requests = history(net)[:3] + [msg(8, msg(1, raw) + num(2, mode)) for raw in items]
    expected = oracle(b"".join(map(frame, requests)))[3:]
    actual = execute(requests)[3:]
    diff = [
        (name, r[:100], got[1][:100])
        for name, (_, r, _), got in zip(items.values(), expected, actual, strict=True)
        if next(fields(r)) != got
    ]
    print(net, mode, len(items), len(diff))
    assert not diff, diff[:4]


def short_signers(a, b, keys, tx, legacy):
    probes = []
    for gas in (300000, 15000, 22000, 25000, 28000, 30000, 34000):
        raw = tx(0, 0, send(a, b, 1), send(b, a, 1), gas=gas)
        probes.append(msg(8, msg(1, raw) + num(2, 1)))
    # The failed rechecks must leave both accounts usable.
    good = [tx(0, 0, send(a, b, 1)), tx(1, 0, send(b, a, 1))]
    probes.extend(msg(8, msg(1, t)) for t in good)
    return [[], good], [0, 0], lambda h: probes if h == 1 else []


def timeout_boundary(net):
    chain = dict(fields(next(fields(history(net)[0]))[1]))[2]

    def scenario(a, b, keys, tx, legacy):
        def check(who, limit, mode):
            addr = (a, b)[who]
            payment = sign(
                keys[who],
                addr,
                chain=chain,
                account=2 + who,
                seq=0,
                timeout=limit,
                messages=[send(addr, (b, a)[who], 1)],
                gas=300000,
                fee_amount=10000,
            )
            return msg(8, msg(1, payment) + num(2, mode))

        return [[], [], []], [], lambda h: [check(0, 1, 0), check(1, 1, 1)]

    compare(net, scenario)


if __name__ == "__main__":
    items = transactions()
    for net in ("empty", "v9-empty"):
        timeout_boundary(net)
        compare(net, short_signers)
        for mode in (0, 1):
            run(net, items, mode)
