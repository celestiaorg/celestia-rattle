"""Quote and collect gas payments that exceed 128 bits before and after scaling."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg, coin
from signed_warp import identifier

PREFIX = b"/hyperlane.core.post_dispatch.v1."
IGP = identifier(b"router_post_dispatch", 4)
LIMIT = 2**150 + 17
PRICE = 2**48 + 5
RATE = 10000000001
COST = (LIMIT + 10) * PRICE * RATE // 10**10


def configure(g, a, b):
    bank = g["bank"]
    bank["balances"][-2]["coins"][-1]["amount"] = str(COST * 5 + 1000000)
    bank["supply"][-1]["amount"] = str(int(bank["supply"][-1]["amount"]) + COST * 5)


def scenario(a, b, keys, tx, legacy):
    def post(name, data=b""):
        return any_msg(PREFIX + b"Msg" + name, msg(1, a) + msg(2, IGP) + data)

    create = any_msg(PREFIX + b"MsgCreateIgp", msg(1, a) + msg(2, b"utia"))
    cfg = (
        num(1, 6)
        + msg(2, msg(1, str(RATE).encode()) + msg(2, str(PRICE).encode()))
        + msg(3, b"10")
    )
    setup = post(b"SetDestinationGasConfig", msg(3, cfg))

    def pay(cap, limit=LIMIT):
        return post(
            b"PayForGas",
            msg(3, b"0x" + b"cc" * 32)
            + num(4, 6)
            + msg(5, str(limit).encode())
            + msg(6, coin(cap)),
        )

    def quote(n, domain=b"6"):
        return msg(
            6,
            msg(1, msg(1, IGP) + msg(2, domain) + msg(3, str(n).encode()))
            + msg(2, PREFIX + b"Query/QuoteGasPayment"),
        )

    cases = [
        [tx(0, 0, create, setup)],
        [tx(0, 1, pay(COST))],
        [tx(0, 2, pay(COST + 1))],
        [tx(0, 3, pay(COST - 1))],
        [tx(0, 4, post(b"Claim"))],
    ]
    probes = [
        quote(2**254),
        quote(2**256 - 1),
        quote(-1),
        quote(-100),
        quote(2**256),
        quote("invalid"),
        quote("012"),
        quote(""),
        quote(1, b"7"),
        quote(1, b"-1"),
        quote(1, b"4294967296"),
        quote(1, b"bad"),
        quote(LIMIT),
        quote(1),
        msg(6, msg(1, msg(1, IGP)) + msg(2, PREFIX + b"Query/Igp")),
    ]
    for i, limit in enumerate([2**254, 2**256 - 1], 5):
        cases.append([tx(0, i, pay(COST, limit))])
    return (
        cases,
        [0, 0, 0, 0 if legacy else 1, 0] + [0 if legacy else 111222] * 2,
        lambda h: probes,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
