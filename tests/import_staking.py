"""Resume staking queues at genesis, including slashed and held entries."""

from hashlib import sha256
from import_grants import when
from protocol import msg, fields
from signed_check import bech32
from signed_scenario import compare
from signed_rewards import operator


def run(net, start):
    def configure(g, a, b):
        nonlocal val
        val = g["genutil"]["gen_txs"][0]["body"]["messages"][0]["validator_address"]
        bank = g["bank"]
        holder = bech32(sha256(b"not_bonded_tokens_pool").digest()[:20])
        bank["balances"].append(
            dict(address=holder.decode(), coins=[dict(amount="100000", denom="utia")])
        )
        bank["supply"][1]["amount"] = str(int(bank["supply"][1]["amount"]) + 100000)
        u = dict(delegator_address=a.decode(), validator_address=val, entries=[])
        r = dict(
            delegator_address=a.decode(),
            validator_src_address=operator(b).decode(),
            validator_dst_address=val,
            entries=[],
        )
        for i, t in enumerate([-1, -1, 3, 99], 1):
            e = dict(
                creation_height=str(i),
                initial_balance=str(i * 10000 + 100),
                completion_time=when(start + t),
                unbonding_on_hold_ref_count=str(int(i == 2)),
            )
            u["entries"].append(dict(e, balance=str(i * 10000), unbonding_id=str(i)))
            r["entries"].append(
                dict(
                    e,
                    shares_dst=f"{i * 10000}.123456789000000000",
                    unbonding_id=str(i + 4),
                )
            )
        g["staking"].update(unbonding_delegations=[u], redelegations=[r])

    val = None

    def scenario(a, b, keys, tx, legacy):
        def queries(h):
            staking = b"/cosmos.staking.v1beta1.Query/"
            return [
                msg(6, msg(1, v) + msg(2, k))
                for k, v in [
                    (
                        b"/cosmos.bank.v1beta1.Query/Balance",
                        msg(1, a) + msg(2, b"utia"),
                    ),
                    (staking + b"ValidatorUnbondingDelegations", msg(1, val.encode())),
                    (staking + b"DelegatorUnbondingDelegations", msg(1, a)),
                    (staking + b"Redelegations", msg(1, a)),
                ]
            ]

        return [[], [], [], []], [], queries

    records = compare(net, scenario, configure)
    replies = [
        dict(fields(next(fields(r))[1])).get(7, b"")
        for q, r, _ in records
        if next(fields(q))[0] == 6
    ]
    assert b"1010000" in replies[0] and b"1040000" in replies[-4]
    assert all(
        b"20100" in r and b"40100" in r and b"30100" not in r for r in replies[-3:]
    )


if __name__ == "__main__":
    run("empty", 1791955755)
    run("v9-empty", 1792048738)
