"""Simulate multi-signer transactions twice, then execute against the same accounts."""

from protocol import fields, msg
from signed_multiple import transaction
from signed_redelegation import history
from signed_scenario import compare
from signed_spend import any_msg, coin
from signed_transfer_errors import configure, send as transfer
from test_bank import send


def run(net):
    chain = dict(fields(next(fields(history(net)[0]))[1]))[2]
    validator = []

    def genesis(g, a, b):
        configure(g, a, b)
        validator.append(
            g["genutil"]["gen_txs"][0]["body"]["messages"][0][
                "validator_address"
            ].encode()
        )

    def scenario(a, b, keys, tx, legacy):
        bank = send(a, b, 100)
        fund = any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, coin(1234)) + msg(2, b),
        )
        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, b) + msg(2, validator[0]) + msg(3, coin(10000)),
        )
        grant = any_msg(
            b"/cosmos.authz.v1beta1.MsgGrant",
            msg(1, a)
            + msg(2, b)
            + msg(
                3,
                msg(
                    1,
                    any_msg(
                        b"/cosmos.authz.v1beta1.GenericAuthorization",
                        msg(1, b"/cosmos.bank.v1beta1.MsgSend"),
                    ),
                ),
            ),
        )
        allowance = any_msg(
            b"/cosmos.feegrant.v1beta1.MsgGrantAllowance",
            msg(1, b)
            + msg(2, a)
            + msg(
                3,
                any_msg(
                    b"/cosmos.feegrant.v1beta1.BasicAllowance", msg(1, coin(10000))
                ),
            ),
        )
        cases = [
            ([0, 1], [bank, fund]),
            ([1, 0], [delegate, bank]),
            ([0, 1], [grant, allowance]),
            ([1, 0], [transfer(b), bank]),
        ]
        if not legacy:
            deposit = any_msg(
                b"/celestia.fibre.v1.MsgDepositToEscrow",
                msg(1, a) + msg(2, coin(100000)),
            )
            cases.append(([1, 0], [fund, deposit]))
        exec_send = any_msg(b"/cosmos.authz.v1beta1.MsgExec", msg(1, b) + msg(2, bank))
        withdraw = any_msg(
            b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",
            msg(1, b) + msg(2, validator[0]),
        )
        undelegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgUndelegate",
            msg(1, b) + msg(2, validator[0]) + msg(3, coin(3000)),
        )
        cases.extend(
            [
                ([1, 0], [exec_send, bank]),
                ([1, 0], [withdraw, bank]),
                ([1, 0], [undelegate, bank]),
            ]
        )
        txs = []
        for i, (order, items) in enumerate(cases):
            txs.append(
                transaction(
                    keys,
                    [a, b],
                    order,
                    1,
                    [i, i],
                    gas=500000,
                    aux=(0,) if i % 2 else (),
                    messages=items,
                    chain=chain,
                    first_account=2,
                    fee_amount=20000,
                )
            )

        def queries(h):
            if h > len(txs):
                return []
            q = msg(
                6,
                msg(1, msg(2, txs[h - 1]))
                + msg(2, b"/cosmos.tx.v1beta1.Service/Simulate"),
            )
            legacy = msg(
                6,
                msg(1, msg(1, txs[h - 1]))
                + msg(2, b"/cosmos.tx.v1beta1.Service/Simulate"),
            )
            app = msg(6, msg(1, txs[h - 1]) + msg(2, b"/app/simulate"))
            return [q, q, legacy, app]

        return [[]] + [[t] for t in txs], [0] * len(txs), queries

    rows = compare(net, scenario, genesis)
    for req, res, _ in rows:
        if next(fields(req))[0] == 6:
            assert dict(fields(next(fields(res))[1])).get(7)


def failures(a, b, keys, tx, legacy):
    values = [
        tx(0, 0, send(a, b, 2000000)),
        tx(0, 0, transfer(a, chan=b"channel-8")),
        tx(0, 0, transfer(a, recipient=b"")),
        tx(0, 7, send(a, b, 10)),
        b"",
        b"foo",
        tx(0, 0, send(a, b, 10), transfer(a, amount=b"5000000")),
        tx(0, 0, transfer(a), send(a, b, 5000000)),
    ]

    def queries(h):
        if h > 1:
            return []
        return [
            msg(6, msg(1, msg(2, t)) + msg(2, b"/cosmos.tx.v1beta1.Service/Simulate"))
            for t in values
        ] + [msg(6, msg(1, t) + msg(2, b"/app/simulate")) for t in values]

    return [[], [tx(0, 0, transfer(a), send(a, b, 10))]], [0], queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        compare(net, failures, configure)
