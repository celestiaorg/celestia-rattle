"""Validator registration and consensus key allowlists."""

from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from protocol import fields, msg
from signed_check import public
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg


def register(
    who,
    key,
    denom=b"utia",
    amount=b"1000",
    minimum=b"1",
    name=b"test",
    commission=None,
):
    kind = b"ed25519" if len(key) == 32 else b"secp256k1"
    pk = any_msg(b"/cosmos.crypto." + kind + b".PubKey", msg(1, key))
    rates = (
        msg(1, b"100000000000000000")
        + msg(2, b"200000000000000000")
        + msg(3, b"50000000000000000")
    )
    if commission is not None:
        rates = b"".join(
            msg(i, str(n * 10**16).encode()) for i, n in enumerate(commission, 1)
        )
    return any_msg(
        b"/cosmos.staking.v1beta1.MsgCreateValidator",
        msg(1, msg(1, name))
        + msg(2, rates)
        + msg(3, minimum)
        + msg(5, operator(who))
        + msg(6, pk)
        + msg(7, msg(1, denom) + msg(2, amount)),
    )


def run(net, allowed):
    ed = (
        ed25519.Ed25519PrivateKey.from_private_bytes(bytes([7]) * 32)
        .public_key()
        .public_bytes_raw()
    )
    secp = public(ec.derive_private_key(7, ec.SECP256K1()))

    def scenario(a, b, keys, tx, legacy):
        first = secp if allowed else ed
        other = ed if allowed else secp
        cases = [[], [tx(0, 0, register(a, secp))]]
        if not allowed:
            cases.append([tx(0, 1, register(a, ed))])
        cases.extend(
            [
                [tx(0, 1 if allowed else 2, register(a, other))],
                [tx(1, 0, register(b, first))],
                [tx(1, 1, register(b, other, denom=b"atom"))],
                [tx(1, 2, register(b, other, amount=b"0"))],
                [tx(1, 3, register(b, other, minimum=b"0"))],
                [tx(1, 4, register(b, other, minimum=b"2000"))],
                [tx(1, 5, register(b, other, name=b""))],
            ]
        )
        failures = [
            ([], 18),
            ([1, -1, 0], 9),
            ([1, 101, 0], 10),
            ([-1, 10, 1], 9),
            ([20, 10, 1], 11),
            ([10, 20, -1], 13),
            ([10, 20, 30], 14),
            ([70, 80, 10], 11),
        ]
        for i, (commission, _) in enumerate(failures, 6):
            cases.append([tx(1, i, register(b, other, commission=commission))])
        cases.append([tx(1, 14, register(b, other, name=b"z" * 71))])
        return (
            cases,
            ([0] if allowed else [6, 0])
            + [4, 5, 18, 18, 18, 16, 18]
            + [code for _, code in failures]
            + [18],
            lambda h: [],
        )

    def params(raw):
        return b"".join(
            msg(k, v + (msg(1, b"secp256k1") if k == 3 and allowed else b""))
            for k, v in fields(raw)
        )

    # celestia-rs differs from Go in the text for the key type.
    name = f"registration-{'secp' if allowed else 'ed'}"
    compare(net, scenario, consensus=params, recorded=name)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for allowed in (False, True):
            run(net, allowed)
