"""ABCI errors from zkISM state and membership value decoding."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from signed_warp import identifier
from staged_ism import CREATE, fixture


def scenario(a, b, keys, tx, legacy):
    source = fixture(("v9-" if legacy else "") + "zkism-forwarding")
    create = any_msg(
        CREATE, msg(1, a) + b"".join(msg(k, source[k]) for k in range(2, 7))
    )

    def call(values, update=False, i=0):
        method = b"UpdateInterchainSecurityModule" if update else b"SubmitMessages"
        return any_msg(
            b"/celestia.zkism.v1.Msg" + method,
            msg(1, identifier(b"router_ism", 42, i))
            + msg(2, bytes(260 if legacy else 356))
            + msg(3, values)
            + msg(4, a),
        )

    def le(n):
        return n.to_bytes(8, "little")

    state = le(32) + bytes(32)
    transition = [
        b"",
        bytes(5),
        le(31),
        le(2049),
        le(32),
        le(32) + b"a",
        state,
        state + le(32) + b"1",
        state * 2,
    ]
    membership = [bytes(n) for n in (0, 3, 32, 37, 64, 70, 73)] + [
        bytes(64) + le(n) for n in (1000001, 1, 0)
    ]
    items = (
        [call(b"", i=8), call(b"", True, 9)]
        + [call(v, True) for v in transition]
        + [call(v) for v in membership]
    )
    return (
        [[tx(0, 0, create)]]
        + [
            [tx(0, i, item) for i, item in enumerate(items[j : j + 3], j + 1)]
            for j in range(0, len(items), 3)
        ],
        [0, 2, 2] + [29] * 8 + [7] + [29] * 9 + [8],
        lambda h: [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
