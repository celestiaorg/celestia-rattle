"""Staking and rewards with share magnitudes wider than a machine integer."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from signed_scenario import compare
from signed_rewards import operator
from signed_registration import register
from delegate_gas import delegate
from undelegate_gas import unbond
from cancel_gas import cancel
from redelegate_gas import move
from claim_errors import claim
from protocol import msg


def run(net):
    op = None
    n = 10**21 + 1234567

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        for entry in g["bank"]["balances"][-2:]:
            entry["coins"][-1]["amount"] = str(3 * n + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + 6 * n)

    def scenario(a, b, keys, tx, legacy):
        dst = operator(b)
        pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        cases = [
            [
                tx(0, 0, delegate(a, op, 2 * n)),
                tx(1, 0, register(b, pub, amount=str(n).encode())),
            ],
            [tx(0, 1, unbond(a, op, n))],
            [tx(0, 2, cancel(a, op, n, 2))],
            [tx(0, 3, move(a, op, dst, n))],
            [tx(0, 4, claim(a, op)), tx(0, 5, claim(a, dst))],
            [tx(0, 6, unbond(a, dst, n))],
            [],
        ]

        def probe(h):
            def get(module, method, body):
                path = b"/cosmos." + module + b".v1beta1.Query/" + method
                return msg(6, msg(2, path) + msg(1, body))

            items = []
            for who, val in ((a, op), (a, dst), (b, dst)):
                pair = msg(1, who) + msg(2, val)
                items.extend(
                    [
                        get(b"staking", b"Delegation", pair),
                        get(b"distribution", b"DelegationRewards", pair),
                        get(b"staking", b"Validator", msg(1, val)),
                    ]
                )
            items.append(get(b"staking", b"Redelegations", msg(1, a)))
            return items

        return cases, [0] * 8, probe

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
