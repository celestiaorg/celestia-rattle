"""A grant can expire between CheckTx and delivery. Rejection precedes EndBlock pruning."""

from protocol import msg, num
from signed_scenario import compare
from signed_allowances import pack
from signed_spend import coin
from simulate_devnets import queries
from test_bank import send


def run(net, periodic):
    def scenario(a, b, keys, tx, legacy):
        expiry = 1792048740 if legacy else 1791955757
        amount = msg(1, coin(50000)) + msg(2, num(1, expiry))
        allowance = pack(b"BasicAllowance", amount)
        if periodic:
            allowance = pack(
                b"PeriodicAllowance",
                msg(1, amount) + msg(2, num(1, 10)) + msg(3, coin(20000)),
            )
        grant = pack(b"MsgGrantAllowance", msg(1, a) + msg(2, b) + msg(3, allowance))
        sponsored = tx(1, 0, send(b, a, 10), granter=a)

        def probe(h):
            q = msg(
                6,
                msg(1, msg(1, b))
                + msg(2, b"/cosmos.feegrant.v1beta1.Query/Allowances"),
            )
            return [q, *queries(sponsored), msg(8, msg(1, sponsored))] if h < 3 else [q]

        return (
            [[tx(0, 0, grant)], [sponsored], [sponsored, tx(1, 0, send(b, a, 1))]],
            [0, 3, 38, 0],
            probe,
        )

    compare(net, scenario)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for periodic in (False, True):
            run(net, periodic)
