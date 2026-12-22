"""Collateral token accounting with a preexisting full-width Warp balance."""

from hashlib import sha256

from import_hyper import configure, hook, mid, token
from protocol import msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin

N = 2**193 + 123456789


def setup(g, a, b):
    configure(g, a, b)
    g["warp"]["tokens"][0]["collateral_balance"] = str(N)
    bank = g["bank"]
    module = bech32(sha256(b"warp").digest()[:20])
    bank["balances"][-2]["coins"][-1]["amount"] = str(2 * N + 1000000)
    bank["balances"].append(
        {"address": module.decode(), "coins": [{"denom": "utia", "amount": str(N)}]}
    )
    supply = bank["supply"][1]
    supply["amount"] = str(int(supply["amount"]) + 3 * N)


def scenario(a, b, keys, tx, legacy):
    def transfer(n):
        return any_msg(
            b"/hyperlane.warp.v1.MsgRemoteTransfer",
            msg(1, a)
            + msg(2, token.encode())
            + num(3, 1)
            + msg(4, mid.encode())
            + msg(5, str(n).encode())
            + msg(6, hook.encode())
            + msg(7, b"123")
            + msg(8, coin(10000)),
        )

    probes = [
        msg(
            6,
            msg(1, msg(1, token.encode()))
            + msg(2, b"/hyperlane.warp.v1.Query/" + method),
        )
        for method in [b"Token", b"BridgedSupply"]
    ]
    return [[tx(0, 0, transfer(N))], [tx(0, 1, transfer(N))]], [0, 0], lambda h: probes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, setup)
