"""Proposal execution after genesis import, including nested grant rollback."""

from hashlib import sha256
from delegate_gas import delegate
from protocol import fields, msg
from signed_check import bech32
from signed_scenario import compare

from import_grants import when


def run(net, staking=False):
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
        conf = g["gov"]
        conf["params"]["quorum"] = "0.000001000000000000"
        conf.update(
            starting_proposal_id=str(len(actions) + 1),
            proposals=[],
            votes=[],
            deposits=[],
        )
        for i, items in enumerate(actions, 1):
            conf["proposals"].append(
                dict(
                    id=str(i),
                    messages=items,
                    status="PROPOSAL_STATUS_VOTING_PERIOD",
                    submit_time=when(start - 50),
                    deposit_end_time=when(start - 10),
                    total_deposit=[funds(10000)],
                    voting_start_time=when(start - 10),
                    voting_end_time=when(start + 3 * i + 6),
                    title="exec",
                    summary="test",
                    proposer=a.decode(),
                )
            )
            conf["votes"].append(
                dict(
                    proposal_id=str(i),
                    voter=a.decode(),
                    options=[
                        dict(option="VOTE_OPTION_YES", weight="1.000000000000000000")
                    ],
                )
            )
            conf["deposits"].append(
                dict(proposal_id=str(i), depositor=a.decode(), amount=[funds(10000)])
            )
        bank = g["bank"]
        bank["balances"].append(dict(address=gov.decode(), coins=[funds(60000)]))
        supply = next(c for c in bank["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + 60000)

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

    records = compare(net, scenario, configure)
    passed = [
        b"proposal_passed" in e
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, e in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in e
    ]
    assert passed == [False, False, True, False, True, False], passed


if __name__ == "__main__":
    for name in ("empty", "v9-empty"):
        run(name)
        run(name, True)
