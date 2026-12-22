"""Proposal execution after genesis import, including Fibre cache rollback."""

from hashlib import sha256
from delegate_gas import delegate
from protocol import fields, msg
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin
from import_grants import when


def proposals(g, a, gov, start, actions, title):
    def funds(n):
        return dict(denom="utia", amount=str(n))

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
                title=title,
                summary="test",
                proposer=a.decode(),
            )
        )
        conf["votes"].append(
            dict(
                proposal_id=str(i),
                voter=a.decode(),
                options=[dict(option="VOTE_OPTION_YES", weight="1.000000000000000000")],
            )
        )
        conf["deposits"].append(
            dict(proposal_id=str(i), depositor=a.decode(), amount=[funds(10000)])
        )
    bank = g["bank"]
    bank["balances"].append(
        dict(address=gov.decode(), coins=[funds(10000 * len(actions))])
    )
    supply = next(c for c in bank["supply"] if c["denom"] == "utia")
    supply["amount"] = str(int(supply["amount"]) + 10000 * len(actions))


def run():
    gov = bech32(sha256(b"gov").digest()[:20])
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        start = 1791955755

        def funds(n):
            return dict(denom="utia", amount=str(n))

        def escrow(method, n):
            return {
                "@type": "/celestia.fibre.v1.Msg" + method,
                "signer": gov.decode(),
                "amount": funds(n),
            }

        spend = {
            "@type": "/cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
            "authority": gov.decode(),
            "recipient": gov.decode(),
            "amount": [funds(100000)],
        }
        deposit = escrow("DepositToEscrow", 50000)
        withdraw = escrow("RequestWithdrawal", 10000)

        def update(seconds):
            return {
                "@type": "/celestia.fibre.v1.MsgUpdateFibreParams",
                "authority": gov.decode(),
                "params": dict(
                    withdrawal_delay=f"{seconds}s",
                    payment_promise_timeout="600s",
                    payment_promise_height_window="100",
                    shard_retention="600s",
                    full_stake_storage_budget="1000000",
                ),
            }

        actions = [
            [withdraw],
            [spend, deposit, update(48000), withdraw, withdraw],
            [spend, deposit, update(52000), withdraw],
            [update(58000), deposit, escrow("RequestWithdrawal", 100000)],
            [withdraw],
            [deposit],
        ]
        proposals(g, a, gov, start, actions, "escrow")

    def scenario(a, b, keys, tx, legacy):
        fund = any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, coin(200000)) + msg(2, a),
        )
        cases = [[tx(0, 0, delegate(a, validator, 200000)), tx(0, 1, fund)]] + [
            [] for _ in range(10)
        ]
        probes = [msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals"))]
        probes.append(msg(6, msg(2, b"/celestia.fibre.v1.Query/Params")))
        probes.extend(
            msg(6, msg(1, msg(1, gov)) + msg(2, path))
            for path in (
                b"/celestia.fibre.v1.Query/EscrowAccount",
                b"/celestia.fibre.v1.Query/Withdrawals",
                b"/cosmos.bank.v1beta1.Query/AllBalances",
            )
        )
        return cases, [0, 0], lambda h: probes

    records = compare("empty", scenario, configure)
    passed = [
        b"proposal_passed" in e
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, e in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in e
    ]
    assert passed == [False, False, True, False, True, True], passed


if __name__ == "__main__":
    run()
