"""Check that transaction simulation discards circuit, bank and vesting writes."""

from signed_scenario import compare
from signed_gas import blobs
from signed_check import bech32, send
from signed_spend import any_msg, coin
from simulate_devnets import queries
from protocol import msg, num, fields


def configure(g, a, b):
    g["circuit"]["account_permissions"] = [
        {"address": a.decode(), "permissions": {"level": "LEVEL_SUPER_ADMIN"}}
    ]


def scenario(a, b, keys, tx, legacy):
    target = b"/cosmos.bank.v1beta1.MsgSend"
    trip = any_msg(
        b"/cosmos.circuit.v1.MsgTripCircuitBreaker", msg(1, a) + msg(2, target)
    )
    grant = any_msg(
        b"/cosmos.circuit.v1.MsgAuthorizeCircuitBreaker",
        msg(1, a) + msg(2, b) + msg(3, num(1, 1) + msg(2, target)),
    )
    new = bech32(bytes([84]) * 20)
    vest = any_msg(
        b"/cosmos.vesting.v1beta1.MsgCreateVestingAccount",
        msg(1, a)
        + msg(2, new)
        + msg(3, coin(20))
        + num(4, 1900000000)
        + num(6, 1700000000),
    )
    transfer = send(a, b, 123)
    blob = blobs(a, 479)
    attempts = [
        [trip],
        [grant],
        [trip, transfer],
        [transfer],
        [vest],
        [vest, vest],
        [transfer, blob],
        [blob, blob],
        [blob, transfer],
        [transfer, vest],
    ]

    def probe(h):
        if h != 1:
            return []
        return [
            q for items in attempts for q in list(queries(tx(0, 0, *items))) * 2
        ]

    return [[], [tx(0, 0, transfer, vest)]], [0], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario, configure)
        replies = [
            dict(fields(next(fields(reply))[1]))
            for req, reply, _ in records
            if next(fields(req))[0] == 6
        ]
        assert len(replies) == 40
        for i in range(0, len(replies), 4):
            assert replies[i : i + 2] == replies[i + 2 : i + 4]
            assert all(
                bool(r.get(7)) == (i // 4 not in (2, 5)) for r in replies[i : i + 2]
            ), (i, replies[i].get(3))
