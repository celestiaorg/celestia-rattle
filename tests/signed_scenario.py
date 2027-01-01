"""Differential runner for signed ABCI histories with two funded accounts."""

import json
import sys
from pathlib import Path

import go_vectors
from commit_vectors import check_output, exe
from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import address, sign
from signed_redelegation import history, values

# go_scenarios.py compares these scripts with Go, including the error texts,
# which celestia-rs does not copy in every case.
# Those where its codes or replies differ too use reference=False.
RECORDED = [
    "ante_errors",
    "bridge_basic",
    "channel_conditions",
    "client_headers",
    "client_trust",
    "controller_validation",
    "exec_coins",
    "feegrant_gas",
    "gov_exec",
    "gov_exec_routes",
    "gov_payouts",
    "gov_recovery",
    "gov_upgrades",
    "ica_conditions",
    "ica_envelopes",
    "ica_packets",
    "ica_receipts",
    "ica_reopen",
    "ica_timeout",
    "local_forward",
    "localhost_check",
    "localhost_packets",
    "packet_ack",
    "packet_noop",
    "refund_hash",
    "safe_clients",
    "safe_queries",
    "safe_staking",
    "safe_wire",
    "settlement_conditions",
    "signed_client_upgrade",
    "signed_hooks",
    "signed_spend",
    "submit_evidence",
    "wide_fees",
]
# These have no recording: two of them use other keys in each run, and Go stops
# at a transaction of signed_client_errors.
TEXTS = [
    *RECORDED,
    "ica_execution",
    "signed_client_errors",
    "signed_registration",
]


def without_logs(raw):
    """Drop logs and events, which can hold an error text, and the hash of them.

    The recorded replies of Go have all of these.
    """
    kind, body = next(fields(raw))

    def strip(result):
        return go_vectors.join((k, v) for k, v in fields(result) if k not in (3, 7))

    if kind in (7, 9):
        return msg(kind, strip(body))
    if kind != 21:
        return raw
    out = [(k, strip(v) if k == 2 else v) for k, v in fields(body) if k not in (1, 5)]
    return msg(kind, go_vectors.join(out))


def compare(
    net,
    scenario,
    configure=None,
    consensus=None,
    before_commit=None,
    after_init=None,
    recorded=None,
    version=None,
    logs=True,
    reference=True,
    fixed_keys=False,
):
    """Compare with celestia-rs, or with Go replies if recorded names them.

    Without a reference, only go_scenarios.py checks the scenario, because
    celestia-rs differs from Go there.
    """
    records = history(net)
    init = dict(fields(next(fields(records[0]))[1]))
    g = json.loads(init[5])
    # Recorded replies need the same accounts and signatures on every run.
    keys = [
        ec.derive_private_key(i + 1, ec.SECP256K1())
        if recorded or fixed_keys
        else ec.generate_private_key(ec.SECP256K1())
        for i in range(2)
    ]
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
    params = consensus(init[3]) if consensus else init[3]
    if version is not None:
        kept = b"".join(msg(k, v) for k, v in fields(params) if k != 4)
        params = kept + msg(4, num(1, version))
    reqs = [
        msg(
            5,
            msg(1, init[1])
            + msg(2, init[2])
            + msg(3, params)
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
    if recorded:
        app = version or dict(fields(dict(fields(params))[4]))[1]
        return go_vectors.check(recorded, app, reqs, logs)
    if not reference:
        return None
    raw = b"".join(map(frame, reqs))
    expected = oracle(raw)
    assert len(expected) == len(reqs)
    actual = check_output([exe, "abci-signed"], input=raw)
    failures = []
    codes = []
    recorded = Path(sys.argv[0]).stem in TEXTS
    for i, ((q, r, _), got) in enumerate(zip(expected, frames(actual), strict=True)):
        if recorded:
            r, got = without_logs(r), without_logs(got)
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
