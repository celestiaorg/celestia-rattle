"""Resume exported validator powers and queues with imported distribution state."""

from base64 import b64encode
from hashlib import sha256
from import_grants import when
from protocol import msg, fields
from signed_check import bech32
from signed_rewards import operator
from signed_scenario import compare


def run(net, start, held, fresh=False, remove=False, commission=False):
    def configure(g, a, b):
        original = g["genutil"]["gen_txs"].pop()["body"]["messages"][0]
        op = operator(a).decode()
        from test_slashing import CONS

        addr = (
            CONS.decode()
            if net == "empty"
            else "celestiavalcons13w4gjvftz8sm9mkjneh6guw2jlc9xzjzhnnxlz"
        )
        g["slashing"]["signing_infos"] = [
            dict(
                address=addr,
                validator_signing_info=dict(
                    address=addr,
                    start_height="0",
                    index_offset="0",
                    jailed_until=when(0),
                    missed_blocks_counter="0",
                    tombstoned=False,
                ),
            )
        ]

        def record(address, pk, jailed):
            return dict(
                operator_address=address,
                consensus_pubkey=pk,
                jailed=jailed,
                status="BOND_STATUS_UNBONDING" if jailed else "BOND_STATUS_BONDED",
                tokens="2000000",
                delegator_shares="101.500000000000000000",
                description=dict(moniker='example "one"'),
                unbonding_height="3" if jailed else "0",
                unbonding_time=when(start - 5),
                commission=dict(
                    commission_rates=original["commission"],
                    update_time=when(start - 100),
                ),
                min_self_delegation="1",
                unbonding_on_hold_ref_count=str(int(held and jailed)),
                unbonding_ids=["1", "2"] if jailed else [],
            )

        other = dict(
            original["pubkey"], key=b64encode(sha256(b"other").digest()).decode()
        )
        g["staking"].update(
            exported=True,
            last_total_power="1",
            last_validator_powers=[dict(address=op, power="1")],
            validators=[
                record(op, original["pubkey"], False),
                record(operator(b).decode(), other, True),
            ],
            delegations=[
                dict(
                    delegator_address=a.decode(),
                    validator_address=op,
                    shares="101.500000000000000000",
                )
            ],
        )
        for p in [b"bonded_tokens_pool", b"not_bonded_tokens_pool"]:
            g["bank"]["balances"].append(
                dict(
                    address=bech32(sha256(p).digest()[:20]).decode(),
                    coins=[dict(amount="2000000", denom="utia")],
                )
            )
        coin = g["bank"]["supply"][1]
        coin["amount"] = str(int(coin["amount"]) + 4000000)
        g["distribution"].update(
            validator_current_rewards=[
                dict(validator_address=op, rewards=dict(period="8", rewards=[]))
            ],
            validator_accumulated_commissions=[
                dict(validator_address=op, accumulated=dict(commission=[]))
            ],
            outstanding_rewards=[dict(validator_address=op, outstanding_rewards=[])],
        )
        if remove:
            g["staking"]["validators"][1].update(
                tokens="0", delegator_shares="0.000000000000000000"
            )
            g["bank"]["balances"].pop()
            coin["amount"] = str(int(coin["amount"]) - 2000000)
            if commission:
                other_op = operator(b).decode()
                g["distribution"]["outstanding_rewards"].append(
                    dict(
                        validator_address=other_op,
                        outstanding_rewards=[
                            dict(denom="utia", amount="9.000000000000000000")
                        ],
                    )
                )
                g["distribution"]["validator_accumulated_commissions"].append(
                    dict(
                        validator_address=other_op,
                        accumulated=dict(
                            commission=[
                                dict(denom="utia", amount="5.500000000000000000")
                            ]
                        ),
                    )
                )
                g["bank"]["balances"].append(
                    dict(
                        address=bech32(sha256(b"distribution").digest()[:20]).decode(),
                        coins=[dict(amount="9", denom="utia")],
                    )
                )
                coin["amount"] = str(int(coin["amount"]) + 9)
        if fresh:
            g["staking"].update(
                exported=False, last_total_power="0", last_validator_powers=[]
            )
            g["staking"]["validators"][0]["status"] = "BOND_STATUS_UNBONDED"
            g["bank"]["balances"].pop(-2)
            g["bank"]["balances"][-1]["coins"][0]["amount"] = "4000000"
            g["slashing"]["signing_infos"] = []

    def scenario(a, b, keys, tx, legacy):
        def queries(h):
            return [
                msg(
                    6,
                    msg(1, msg(1, operator(x)))
                    + msg(2, b"/cosmos.staking.v1beta1.Query/Validator"),
                )
                for x in (a, b)
            ]

        return [[], [], [], []], [], queries

    records = compare(net, scenario, configure)
    if remove:
        replies = [
            dict(fields(next(fields(r))[1]))
            for q, r, _ in records
            if next(fields(q))[0] == 6
        ]
        assert [r.get(1, 0) != 0 for r in replies] == [False] * 5 + [
            not held,
            False,
            not held,
        ]
        return
    states = [
        dict(fields(dict(fields(dict(fields(next(fields(r))[1]))[7]))[1]))[4]
        for q, r, _ in records
        if next(fields(q))[0] == 6
    ]
    assert states == [3, 2, 3, 2, 3, 2 if held else 1, 3, 2 if held else 1]
    from protocol import oracle, frame
    from signed_check import execute

    init = next(fields(records[0][0]))[1]
    for i in (0, 1):
        prefix, sep, suffix = init.rpartition(b'"tokens": "2000000"')
        assert sep
        if i == 0:
            prefix = prefix.replace(sep, b'"tokens": "2000001"')
        else:
            sep = b'"tokens": "2000001"'
        req = msg(5, prefix + sep + suffix)
        expected = next(fields(oracle(frame(req))[0][1]))
        got = execute([req])[0]
        assert expected[0] == 1 and expected == got, (expected, got)


if __name__ == "__main__":
    for net, start in [("empty", 1791955755), ("v9-empty", 1792048738)]:
        run(net, start, False, True)
        for held in [False, True]:
            run(net, start, held)
            run(net, start, held, remove=True)
        run(net, start, False, remove=True, commission=True)
