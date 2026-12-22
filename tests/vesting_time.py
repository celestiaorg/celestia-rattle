"""Import signed vesting schedules and spend across the Unix epoch."""

from protocol import msg
from signed_scenario import compare
from test_bank import send
from test_vesting import TYPES, coins


def run(net, kind, expired):
    start = -100
    now = 1791955755 if net == "empty" else 1792048738
    end = -10 if expired else now * 2 + 100

    def configure(g, a, b):
        base = g["auth"]["accounts"][-2]
        del base["@type"]
        v = {
            "@type": "/cosmos.vesting.v1beta1." + kind,
            "base_vesting_account": {
                "base_account": base,
                "original_vesting": coins(800000),
                "end_time": str(end),
            },
        }
        if kind != TYPES[1]:
            v["start_time"] = str(start)
        if kind == TYPES[2]:
            split = -20
            v["vesting_periods"] = [
                {"length": str(split - start), "amount": coins(400000)},
                {"length": str(end - split), "amount": coins(400000)},
            ]
        g["auth"]["accounts"][-2] = v

    def scenario(a, b, keys, tx, legacy):
        probes = [
            msg(6, msg(1, msg(1, a)) + msg(2, path))
            for path in (
                b"/cosmos.auth.v1beta1.Query/Account",
                b"/cosmos.bank.v1beta1.Query/SpendableBalances",
            )
        ]
        return (
            [[], [tx(0, 0, send(a, b, 500000))], [tx(0, 1, send(a, b, 150000))]],
            [0, 0] if expired else ([5, 0] if kind == TYPES[1] else [0, 5]),
            lambda h: probes,
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in TYPES[:3]:
            for expired in (True, False):
                run(net, kind, expired)
