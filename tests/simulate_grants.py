"""Simulation uses a fee allowance without committing the fee or its revocation."""

from protocol import msg, fields
from signed_scenario import compare
from signed_spend import any_msg, coin
from test_bank import send

PREFIX = b"/cosmos.feegrant.v1beta1."


def scenario(a, b, keys, tx, legacy):
    basic = any_msg(PREFIX + b"BasicAllowance", msg(1, coin(20000)))
    allowance = any_msg(
        PREFIX + b"AllowedMsgAllowance",
        msg(1, basic) + msg(2, b"/cosmos.bank.v1beta1.MsgSend"),
    )
    grant = any_msg(
        PREFIX + b"MsgGrantAllowance", msg(1, a) + msg(2, b) + msg(3, allowance)
    )
    denied = any_msg(
        b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress", msg(1, b) + msg(2, a)
    )

    def pay(i):
        return tx(1, i, send(b, a, 5), granter=a)

    def queries(h):
        seq = h - 1
        probes = [
            pay(seq),
            tx(1, seq, denied, granter=a),
            tx(1, seq, send(b, a, 2000000), granter=a),
            pay(seq),
        ]
        return (
            [
                msg(
                    6,
                    msg(1, msg(2, t)) + msg(2, b"/cosmos.tx.v1beta1.Service/Simulate"),
                )
                for t in probes
            ]
            + [msg(6, msg(1, t) + msg(2, b"/app/simulate")) for t in probes]
            + [msg(6, msg(1, msg(1, b)) + msg(2, PREFIX + b"Query/Allowances"))]
        )

    return [[tx(0, 0, grant)], [pay(0)], [pay(1)]], [0, 0, 0], queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        rows = compare(net, scenario)
        replies = [
            dict(fields(next(fields(r))[1]))
            for q, r, _ in rows
            if next(fields(q))[0] == 6
            and dict(fields(next(fields(q))[1]))[2] != b"/app/simulate"
        ]
        assert [r.get(1, 0) for r in replies] == [0, 6, 6, 0, 0] * 2 + [6, 6, 6, 6, 0]
