"""Exercise full-width, mixed-coin vesting on both sides of a release."""

from delegate_gas import delegate
from protocol import msg
from signed_scenario import compare
from test_bank import send
from test_vesting import TYPES
from undelegate_gas import unbond


def run(net, kind):
    n = 2**249 + 1
    start = 1791955755 if net == "empty" else 1792048738
    op = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        g["staking"]["params"]["unbonding_time"] = "3s"
        base = g["auth"]["accounts"][-2]
        del base["@type"]

        def coins(x):
            return [{"denom": d, "amount": str(x)} for d in ("atom", "utia")]

        vest = {
            "base_account": base,
            "original_vesting": coins(n),
            "end_time": str(start + 20),
            "delegated_free": [{"denom": "atom", "amount": "9"}],
            "delegated_vesting": [{"denom": "atom", "amount": "7"}],
        }
        account = {
            "@type": "/cosmos.vesting.v1beta1." + kind,
            "base_vesting_account": vest,
        }
        if kind == TYPES[3]:
            vest["end_time"] = "0"
        if kind in (TYPES[0], TYPES[2]):
            account["start_time"] = str(start)
        if kind == TYPES[2]:
            account["vesting_periods"] = [
                {"length": "10", "amount": coins(n // 2)},
                {"length": "10", "amount": coins(n - n // 2)},
            ]
        g["auth"]["accounts"][-2] = account
        g["bank"]["balances"][-2]["coins"][-1]["amount"] = str(1000000 + n)
        g["bank"]["balances"][-2]["coins"][0]["amount"] = str(n + 1000)
        g["bank"]["supply"][0]["amount"] = str(n + 1000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + n)

    def scenario(a, b, keys, tx, legacy):
        cases = [
            [tx(0, 0, send(a, b, n)), tx(0, 1, delegate(a, op, 200000))],
            [tx(0, 2, unbond(a, op, 100000))],
            [tx(0, 3, send(a, b, n // 2))],
            [],
            [],
            [tx(0, 4, send(a, b, n // 2))],
        ]
        methods = [
            (b"bank.v1beta1.Query/SpendableBalances", msg(1, a)),
            (
                b"bank.v1beta1.Query/SpendableBalanceByDenom",
                msg(1, a) + msg(2, b"utia"),
            ),
            (b"auth.v1beta1.Query/Account", msg(1, a)),
            (b"bank.v1beta1.Query/AllBalances", msg(1, a)),
        ]
        probes = [
            msg(6, msg(1, data) + msg(2, b"/cosmos." + path)) for path, data in methods
        ]
        return (
            cases,
            [
                5,
                0,
                0,
                0 if kind in (TYPES[0], TYPES[2]) else 5,
                5 if kind == TYPES[3] else 0,
            ],
            lambda h: probes,
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in TYPES:
            run(net, kind)
