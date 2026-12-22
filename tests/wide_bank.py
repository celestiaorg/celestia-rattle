"""Send and query full-width bank balances with ordinary utia fees."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from wide_grants import MAX
from signed_check import bech32

DENOM = b"wide"


def configure(g, a, b):
    asset = dict(denom=DENOM.decode(), amount=str(MAX))
    g["bank"]["balances"][-2]["coins"].append(asset)
    g["bank"]["supply"].append(asset)


def scenario(a, b, keys, tx, legacy):
    c = bech32(bytes([28]) * 20)

    def coin(n, d=DENOM):
        return msg(1, d) + msg(2, str(n).encode())

    def send(x, y, n, d=DENOM):
        return any_msg(
            b"/cosmos.bank.v1beta1.MsgSend", msg(1, x) + msg(2, y) + msg(3, coin(n, d))
        )

    def multi(n, left, right):
        def payment(who, x):
            return msg(1, who) + msg(2, coin(x))

        return any_msg(
            b"/cosmos.bank.v1beta1.MsgMultiSend",
            msg(1, payment(a, n))
            + msg(2, payment(b, left))
            + msg(2, payment(c, right)),
        )

    half = 2**255
    steps = [
        [tx(0, 0, send(a, b, MAX, b"utia"))],
        [tx(0, 1, send(a, b, half))],
        [tx(0, 2, send(a, b, half))],
        [tx(1, 0, send(b, a, half))],
        [tx(0, 3, multi(MAX, half, half))],
        [tx(0, 4, multi(MAX, half, half - 1))],
        [tx(1, 1, send(b, c, half))],
        [tx(0, 5, send(a, b, 1))],
    ]

    def probe(h):
        def query(method, data):
            return msg(
                6, msg(1, data) + msg(2, b"/cosmos.bank.v1beta1.Query/" + method)
            )

        return [
            query(m, msg(1, who) + msg(2, DENOM))
            for m in (b"Balance", b"SpendableBalanceByDenom")
            for who in (a, b, c)
        ] + [query(b"SupplyOf", msg(1, DENOM))]

    return steps, [5, 0, 5, 0, 111222, 0, 0, 5], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
