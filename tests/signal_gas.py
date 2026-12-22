"""Meter version signals, voting-power scans, and provider registrations."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from gas_steps import second_block
from protocol import msg, num
from signed_registration import register
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg


def run(net, bonded):
    n = 10**19 if bonded else 1000

    def configure(g, a, b):
        if bonded:
            g["bank"]["balances"][-2]["coins"][-1]["amount"] = str(n + 1000000)
            supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
            supply["amount"] = str(int(supply["amount"]) + n)

    actions = {}

    def setup(a, b, keys, tx, legacy):
        key = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        op = operator(a)
        create = register(a, key, amount=str(n).encode())
        signal = any_msg(
            b"/celestia.signal.v1.MsgSignalVersion", msg(1, op) + num(2, 11)
        )
        upgrade = any_msg(b"/celestia.signal.v1.MsgTryUpgrade", msg(1, a))

        def action(*messages):
            return lambda limit: tx(0, 1, *messages, gas=limit)

        actions["tally"] = action(signal, upgrade)
        if bonded:
            actions["signal"] = action(signal)
            actions["empty"] = action(upgrade)
            if not legacy:
                provider = any_msg(
                    b"/celestia.valaddr.v1.MsgSetFibreProviderInfo",
                    msg(1, op) + msg(2, b"node.example.org:9090"),
                )
                actions["provider"] = action(provider)
        return [[tx(0, 0, create)], []], [0], lambda h: []

    records = compare(net, setup, configure)
    for name, make in actions.items():
        second_block(net, name, records, make, limit=45000)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for bonded in (False, True):
            run(net, bonded)
