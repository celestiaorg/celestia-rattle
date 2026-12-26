"""Proposal execution after genesis import, including nested grant rollback."""

from hashlib import sha256
from unittest.mock import patch
from delegate_gas import delegate
from protocol import fields, msg
import go_vectors
from signed_check import bech32, execute
from signed_scenario import compare

from gov_escrow import proposals


def run(net, staking=False, depth=0, **options):
    gov = bech32(sha256(b"gov").digest()[:20])
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        start = 1791955755 if net == "empty" else 1792048738

        def funds(n):
            return dict(denom="utia", amount=str(n))

        def send(amount, source=a):
            return {
                "@type": "/cosmos.bank.v1beta1.MsgSend",
                "from_address": source.decode(),
                "to_address": b.decode(),
                "amount": [funds(amount)],
            }

        def execute(*actions):
            return {
                "@type": "/cosmos.authz.v1beta1.MsgExec",
                "grantee": gov.decode(),
                "msgs": list(actions),
            }

        g["authz"]["authorization"] = [
            dict(
                granter=a.decode(),
                grantee=gov.decode(),
                authorization={
                    "@type": "/cosmos.bank.v1beta1.SendAuthorization",
                    "spend_limit": [funds(20000)],
                },
            )
        ]
        actions = [
            [execute(send(1, b))],
            [execute(send(5000), send(20000))],
            [execute(send(3000), send(2000))],
            [execute(send(15000)), execute(send(1))],
            [execute(send(15000))],
            [execute(send(1))],
        ]
        if staking:
            g["authz"]["authorization"].append(
                dict(
                    granter=a.decode(),
                    grantee=gov.decode(),
                    authorization={
                        "@type": "/cosmos.authz.v1beta1.GenericAuthorization",
                        "msg": "/cosmos.staking.v1beta1.MsgDelegate",
                    },
                )
            )

            def stake(amount):
                return {
                    "@type": "/cosmos.staking.v1beta1.MsgDelegate",
                    "delegator_address": a.decode(),
                    "validator_address": validator.decode(),
                    "amount": funds(amount),
                }

            actions = [
                [execute(stake(10000), send(30000))],
                [execute(send(1000), stake(10000000))],
                [execute(stake(10000), send(5000))],
                [execute(send(15000)), execute(stake(10000000))],
                [execute(send(15000), stake(30000))],
                [execute(stake(5000)), execute(send(1))],
            ]
        if depth == 1:
            # The outer grant only permits the module to act as b. The
            # spend limit on a -> b is checked by the second dispatcher.
            g["authz"]["authorization"][0]["grantee"] = b.decode()
            g["authz"]["authorization"].append(
                dict(
                    granter=b.decode(),
                    grantee=gov.decode(),
                    authorization={
                        "@type": "/cosmos.authz.v1beta1.GenericAuthorization",
                        "msg": "/cosmos.authz.v1beta1.MsgExec",
                    },
                )
            )
            for batch in actions:
                for action in batch:
                    action["grantee"] = b.decode()
            actions[0] = [dict(execute(send(1)), grantee=a.decode())]
        for _ in range(depth):
            actions = [[execute(*batch)] for batch in actions]
        proposals(g, a, gov, start, actions, "exec")

    def scenario(a, b, keys, tx, legacy):
        cases = [[tx(0, 0, delegate(a, validator, 200000))]] + [[] for _ in range(10)]
        probes = [
            msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals")),
            msg(
                6,
                msg(1, msg(1, gov))
                + msg(2, b"/cosmos.authz.v1beta1.Query/GranteeGrants"),
            ),
        ]
        if depth == 1:
            probes.append(
                msg(
                    6,
                    msg(1, msg(1, b))
                    + msg(2, b"/cosmos.authz.v1beta1.Query/GranteeGrants"),
                )
            )
        probes.append(
            msg(
                6,
                msg(1, msg(1, a) + msg(2, validator))
                + msg(2, b"/cosmos.staking.v1beta1.Query/Delegation"),
            )
        )
        probes.extend(
            msg(
                6,
                msg(1, msg(1, who)) + msg(2, b"/cosmos.bank.v1beta1.Query/AllBalances"),
            )
            for who in (a, b)
        )
        return cases, [0], lambda h: probes

    records = compare(net, scenario, configure, **options)
    passed = [
        b"proposal_passed" in e
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, e in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in e
    ]
    assert passed == [False, False, True, False, True, False], passed


def refused(net):
    """Go v9.0.8, v10.6.0 and v11.0.3 panic when they import nine nested messages."""

    class Checked(Exception):
        pass

    def check(name, app, requests, logs):
        (_, reply), *_ = execute(requests[:1])
        assert b"panic: max depth exceeded" in reply, reply[:200]
        raise Checked

    with patch.object(go_vectors, "check", check):
        try:
            run(net, True, depth=9, recorded="unused")
        except Checked:
            return
    raise AssertionError("not checked")


if __name__ == "__main__":
    for name in ("empty", "v9-empty"):
        run(name)
        run(name, True)
        run(name, depth=1)
        run(name, True, depth=2)
        run(name, True, depth=8)
        refused(name)
