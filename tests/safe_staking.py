"""Compare module-safe staking queries before and after cached staking writes."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from delegate_gas import delegate
from protocol import msg, num
from redelegate_gas import move
from safe_queries import request
from signed_registration import register
from signed_rewards import operator
from signed_scenario import compare
from undelegate_gas import unbond


def run(net, mode):
    op = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def scenario(a, b, keys, tx, legacy):
        dst = operator(b)
        src = msg(1, op)
        acc = msg(1, a)
        pair = acc + msg(2, op)
        triple = pair + msg(3, dst)

        def q(method, raw=b""):
            return b"/cosmos.staking.v1beta1.Query/" + method, raw

        def query(*args):
            return request(a, *args)

        if mode == "errors":
            items = [
                q(b"Validator"),
                q(b"Validator", msg(1, dst)),
                q(b"Validator", msg(1, b"bad")),
                q(b"Validators", msg(1, b"invalid")),
                q(b"Delegation", pair),
                q(b"DelegatorValidator", pair),
                q(b"UnbondingDelegation", pair),
                q(b"Redelegations", triple),
                q(b"Redelegations"),
                q(b"HistoricalInfo", num(1, 500)),
                q(b"HistoricalInfo", num(1, 2**64 - 1)),
            ]
            return (
                [[], *[[tx(0, i, query(item))] for i, item in enumerate(items)]],
                [1] * len(items),
                lambda h: [],
            )
        pub = ed25519.Ed25519PrivateKey.from_private_bytes(bytes(32)).public_key().public_bytes_raw()
        start = [tx(1, 0, register(b, pub)), tx(0, 0, delegate(a, op, 500000))]
        queries = [
            q(b"Validator", src),
            q(b"Validators"),
            q(b"Validators", msg(1, b"BOND_STATUS_UNBONDED")),
            q(b"Delegation", pair),
            q(b"DelegatorValidator", pair),
            q(b"ValidatorDelegations", src),
            q(b"DelegatorDelegations", acc),
            q(b"DelegatorValidators", acc),
            q(b"Pool"),
            q(b"Params"),
            q(b"HistoricalInfo", num(1, 1)),
        ]
        unbonded = [
            q(b"UnbondingDelegation", pair),
            q(b"DelegatorUnbondingDelegations", acc),
            q(b"ValidatorUnbondingDelegations", src),
        ]
        red = [
            q(b"Redelegations", triple),
            q(b"Redelegations", acc),
            q(b"Redelegations", msg(2, op)),
        ]
        if mode == "cached":
            return (
                [
                    start,
                    [tx(0, 1, unbond(a, op, 50000), query(*unbonded), gas=700000)],
                    [tx(0, 2, move(a, op, dst, 50000), query(*red), gas=700000)],
                    [tx(0, 3, query(*queries, *red, *unbonded), gas=700000)],
                ],
                [0] * 5,
                lambda h: [],
            )
        items = [*queries, *unbonded, *red]
        cases = [
            start,
            [tx(0, 1, unbond(a, op, 50000)), tx(0, 2, move(a, op, dst, 50000))],
            *[[tx(0, i + 3, query(item))] for i, item in enumerate(items)],
        ]
        return cases, [0] * (len(items) + 4), lambda h: []

    compare(net, scenario, configure, recorded=f"safe-staking-{mode}")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("errors", "single", "cached"):
            run(net, mode)
