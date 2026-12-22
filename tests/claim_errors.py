"""Check distribution claim errors before any reward period is closed."""

from protocol import msg
from signed_rewards import operator
from signed_spend import any_msg
from signed_scenario import compare
from simulate_devnets import queries
from gas_steps import isolated


def claim(a, val):
    return any_msg(
        b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",
        msg(1, a) + msg(2, val),
    )


def commission(a):
    return any_msg(
        b"/cosmos.distribution.v1beta1.MsgWithdrawValidatorCommission",
        msg(1, operator(a)),
    )


def run(net):
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def scenario(a, b, keys, tx, legacy):
        actions = [
            claim(a, v)
            for v in (b"", b"abc", a, operator(b), validator, validator.upper())
        ] + [commission(a)]
        raw = [tx(0, i, t) for i, t in enumerate(actions)]
        return (
            [[], raw],
            [7, 7, 7, 3, 5, 5, 7],
            lambda h: [q for t in raw for q in queries(t)] if h == 1 else [],
        )

    compare(net, scenario, configure)
    a, b, check = isolated(net, configure)
    for item, code in [(claim(a, validator), 5), (commission(a), 7)]:
        limit = 60000
        for i in range(80):
            r = check("claim", [item], limit)
            if r.get(1) != 11:
                assert r[1] == code
                print(net, i + 1, "boundaries", code)
                break
            assert limit < r[6] < 300000
            limit = r[6]
        else:
            raise AssertionError("no claim error")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
