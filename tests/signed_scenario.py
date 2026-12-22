"""Differential runner for signed ABCI histories with two funded accounts."""

import json

from commit_vectors import check_output, exe
from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import address, sign
from signed_redelegation import history, values


def compare(
    net, scenario, configure=None, consensus=None, before_commit=None, after_init=None
):
    records = history(net)
    init = dict(fields(next(fields(records[0]))[1]))
    g = json.loads(init[5])
    keys = [ec.generate_private_key(ec.SECP256K1()) for _ in range(2)]
    a, b = map(address, keys)
    for i, addr in enumerate((a, b), 2):
        g["auth"]["accounts"].append(
            dict(
                g["auth"]["accounts"][0],
                address=addr.decode(),
                pub_key=None,
                account_number=str(i),
                sequence="0",
            )
        )
        g["bank"]["balances"].append(
            {
                "address": addr.decode(),
                "coins": [{"denom": "utia", "amount": "1000000"}],
            }
        )
    g["bank"]["supply"][0]["amount"] = str(
        int(g["bank"]["supply"][0]["amount"]) + 2000000
    )
    other = {"denom": "atom", "amount": "1000"}
    g["bank"]["balances"][-2]["coins"].insert(0, other)
    g["bank"]["supply"].insert(0, other.copy())
    if configure:
        configure(g, a, b)
    reqs = [
        msg(
            5,
            msg(1, init[1])
            + msg(2, init[2])
            + msg(3, consensus(init[3]) if consensus else init[3])
            + msg(5, json.dumps(g).encode())
            + num(6, init[6]),
        )
    ]

    def tx(who, seq, *items, granter=b"", gas=300000):
        return sign(
            keys[who],
            (a, b)[who],
            seq=seq,
            account=2 + who,
            chain=init[2],
            messages=items,
            gas=gas,
            fee_amount=10000,
            granter=granter,
        )

    cases, want, queries = scenario(a, b, keys, tx, net.startswith("v9-"))
    if after_init:
        reqs.extend(after_init())
    for h, txs in enumerate(cases, 1):
        body = next(fields(records[2 * h - 1]))[1]
        reqs.append(msg(20, b"".join(msg(1, t) for t in txs) + body))
        if before_commit:
            reqs.extend(before_commit(h))
        reqs.append(msg(11))
        reqs.extend(queries(h))
    raw = b"".join(map(frame, reqs))
    expected = oracle(raw)
    assert len(expected) == len(reqs)
    actual = check_output([exe, "abci-signed"], input=raw)
    failures = []
    codes = []
    for i, ((q, r, _), got) in enumerate(zip(expected, frames(actual), strict=True)):
        if next(fields(q))[0] == 20:

            def results(reply):
                return [dict(fields(x)) for x in values(next(fields(reply))[1], 2)]

            codes.extend(x.get(1, 0) for x in results(r))
            if r != got:
                for x, y in zip(results(r), results(got), strict=True):
                    if x != y:
                        failures.append(
                            (
                                i,
                                [
                                    (k, str(x.get(k))[:135], str(y.get(k))[:135])
                                    for k in set(x) | set(y)
                                    if x.get(k) != y.get(k)
                                ],
                            )
                        )
        if got != r:
            failures.append((i, "reply", r[:95], got[:95]))
    print(net, codes)
    assert not failures, failures[:9]
    assert codes == want
    return expected
