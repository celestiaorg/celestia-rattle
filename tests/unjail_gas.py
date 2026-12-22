"""Compare jail recovery and missing self-delegation against x/slashing."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from gas_steps import second_block
from signed_scenario import compare
from signed_registration import register
from signed_rewards import operator
from delegate_gas import delegate
from undelegate_gas import unbond
from protocol import msg
from signed_spend import any_msg


def unjail(op):
    return any_msg(b"/cosmos.slashing.v1beta1.MsgUnjail", msg(1, op))


def run(net, kind):
    make = None

    def scenario(a, b, keys, tx, legacy):
        nonlocal make
        pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        op = operator(a)
        start = [tx(0, 0, register(a, pub, minimum=b"900"))]
        if kind == "errors":
            start.extend(
                [
                    tx(1, 0, unjail(operator(b))),
                    tx(0, 1, unjail(op)),
                    tx(1, 1, delegate(b, op, 500)),
                    tx(0, 2, unbond(a, op, 500)),
                    tx(0, 3, unjail(op)),
                    tx(0, 4, unbond(a, op, 500)),
                    tx(0, 5, unjail(op)),
                ]
            )
            return [start, []], [0, 3, 5, 0, 0, 7, 0, 19], lambda h: []
        start.extend([tx(0, 1, unbond(a, op, 500)), tx(0, 2, delegate(a, op, 500))])

        def make(gas):
            return tx(0, 3, unjail(op.upper()), gas=gas)

        return [start, []], [0] * len(start), lambda h: []

    records = compare(net, scenario)
    if kind != "errors":
        second_block(net, kind, records, make, limit=45000)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in ("errors", "unjail"):
            run(net, kind)
