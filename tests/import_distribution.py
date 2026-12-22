"""Check exported distribution records, account backing and commission payout."""

from hashlib import sha256
from protocol import msg, num, fields, frame, oracle
from signed_check import bech32, execute
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg

PREFIX = b"/cosmos.distribution.v1beta1."


def configure(g, a, b):
    op = operator(a).decode()

    def coins(atom, tia):
        return [dict(denom="atom", amount=atom), dict(denom="utia", amount=tia)]

    def row(**kw):
        return dict(validator_address=op, **kw)

    d = g["distribution"]
    d.update(
        fee_pool=dict(
            community_pool=coins("0.500000000000000000", "12.250000000000000000")
        ),
        delegator_withdraw_infos=[
            dict(delegator_address=a.decode(), withdraw_address=b.decode())
        ],
        outstanding_rewards=[
            row(
                outstanding_rewards=coins(
                    "3.750000000000000000", "9.750000000000000000"
                )
            )
        ],
        validator_accumulated_commissions=[
            row(
                accumulated=dict(
                    commission=coins("2.500000000000000000", "5.250000000000000000")
                )
            )
        ],
        validator_current_rewards=[
            row(
                rewards=dict(
                    rewards=coins("1.250000000000000000", "4.500000000000000000"),
                    period="8",
                )
            )
        ],
        validator_historical_rewards=[
            row(
                period="7",
                rewards=dict(
                    reference_count=2,
                    cumulative_reward_ratio=coins(
                        "0.100000000000000000", "0.200000000000000000"
                    ),
                ),
            )
        ],
        delegator_starting_infos=[
            row(
                delegator_address=b.decode(),
                starting_info=dict(
                    previous_period="7", stake="100.000000000000000000", height="2"
                ),
            )
        ],
        validator_slash_events=[
            row(
                height="4",
                period="7",
                validator_slash_event=dict(
                    validator_period="7", fraction="0.125000000000000000"
                ),
            )
        ],
    )
    bank = g["bank"]
    account = bech32(sha256(b"distribution").digest()[:20])
    bank["balances"].append(dict(address=account.decode(), coins=coins("4", "22")))
    for entry, n in zip(bank["supply"], (4, 22), strict=True):
        entry["amount"] = str(int(entry["amount"]) + n)


def scenario(a, b, keys, tx, legacy):
    val = msg(1, operator(a))
    claim = any_msg(PREFIX + b"MsgWithdrawValidatorCommission", val)
    queries = [
        msg(6, msg(1, data) + msg(2, PREFIX + b"Query/" + method))
        for method, data in (
            (b"CommunityPool", b""),
            (b"ValidatorOutstandingRewards", val),
            (b"ValidatorCommission", val),
            (b"DelegatorWithdrawAddress", msg(1, a)),
            (b"ValidatorSlashes", val + num(3, 10)),
        )
    ]
    queries.append(
        msg(
            6,
            msg(1, msg(1, b) + msg(2, b"atom"))
            + msg(2, b"/cosmos.bank.v1beta1.Query/Balance"),
        )
    )
    return [[], [tx(0, 0, claim)], []], [0], lambda h: queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        replies = compare(net, scenario, configure)
        results = [
            dict(fields(next(fields(r))[1]))
            for q, r, _ in replies
            if next(fields(q))[0] == 6
        ]
        assert results[1][1] == results[2][1] == 6
        assert dict(fields(dict(fields(results[11][7]))[1]))[2] == b"2"
        # Preserve total supply but assign more decimal liabilities than the bank holds.
        init = next(fields(replies[0][0]))[1].replace(
            b"12.250000000000000000", b"13.250000000000000000"
        )
        req = msg(5, init)
        expected = next(fields(oracle(frame(req))[0][1]))
        got = execute([req])[0]
        assert expected[0] == got[0] == 1, (expected, got)
        assert got == expected
