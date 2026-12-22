"""Differential distribution address validation, precedence and metering."""

from hashlib import sha256
from protocol import msg
from signed_check import bech32
from signed_rewards import operator
from signed_spend import any_msg
from signed_scenario import compare
from simulate_devnets import queries
from gas_steps import isolated


def change(a, to):
    return any_msg(
        b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress", msg(1, a) + msg(2, to)
    )


def run(net, enabled):
    def configure(g, a, b):
        g["distribution"]["params"]["withdraw_addr_enabled"] = enabled

    def scenario(a, b, keys, tx, legacy):
        module = bech32(sha256(b"distribution").digest()[:20])
        targets = [b"", b"bad", operator(a), module, module.upper(), b, b.upper(), a]
        raw = [tx(0, i, change(a, d)) for i, d in enumerate(targets)]

        def probe(h):
            if h == 1:
                return [q for t in raw for q in queries(t)]
            return [
                msg(
                    6,
                    msg(
                        2,
                        b"/cosmos.distribution.v1beta1.Query/DelegatorWithdrawAddress",
                    )
                    + msg(1, msg(1, a)),
                )
            ]

        return [[], raw], [7, 7, 7, 4, 4] + [0 if enabled else 8] * 3, probe

    compare(net, scenario, configure)


def gas(net):
    a, b, check = isolated(net)
    limit = 60000
    for i in range(80):
        r = check("withdraw address", [change(a, b)], limit)
        if r.get(1) != 11:
            assert r.get(1, 0) == 0
            print(net, i + 1, "boundaries")
            return
        assert limit < r[6] < 300000
        limit = r[6]
    raise AssertionError("no success")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for enabled in (True, False):
            run(net, enabled)
        gas(net)
