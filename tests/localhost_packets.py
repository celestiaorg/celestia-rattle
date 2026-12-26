"""Relay ICS-20 through a pair of local channels using the sentinel connection."""

import json
from hashlib import sha256
from protocol import msg, num
from signed_spend import any_msg
from signed_transfer_errors import send
from signed_scenario import compare

CLIENT = "09-localhost"
HOP = b"connection-localhost"
PORT = b"transfer"
A = b"channel-0"
B = b"channel-1"
VERSION = b"ics20-1"
SENTINEL = b"\x01"


def configure(g, a, b):
    g["ibc"]["client_genesis"]["params"]["allowed_clients"].append(CLIENT)


def relay(name, body):
    return any_msg(b"/ibc.core.channel.v1.Msg" + name, body)


def handshake(a, proof=SENTINEL):
    port = msg(1, PORT)

    def state(n, peer=b""):
        cp = port + (msg(2, peer) if peer else b"")
        return num(1, n) + num(2, 1) + msg(3, cp) + msg(4, HOP) + msg(5, VERSION)

    h = num(2, 1)
    return [
        relay(b"ChannelOpenInit", port + msg(2, state(1)) + msg(3, a)),
        relay(
            b"ChannelOpenTry",
            port
            + msg(3, state(2, A))
            + msg(4, VERSION)
            + msg(5, proof)
            + msg(6, h)
            + msg(7, a),
        ),
        relay(
            b"ChannelOpenAck",
            port
            + msg(2, A)
            + msg(3, B)
            + msg(4, VERSION)
            + msg(5, proof)
            + msg(6, h)
            + msg(7, a),
        ),
        relay(
            b"ChannelOpenConfirm",
            port + msg(2, B) + msg(3, proof) + msg(4, h) + msg(5, a),
        ),
    ]


def payments(
    a,
    b,
    timeout=1900000000000000000,
    proof=SENTINEL,
    returning=False,
    memo=b"",
    relayer=None,
    seq=1,
):
    relayer = relayer or a
    src, dst = (B, A) if returning else (A, B)
    denom = "transfer/channel-1/utia" if returning else "utia"
    token = (
        b"ibc/" + sha256(denom.encode()).hexdigest().upper().encode()
        if returning
        else b"utia"
    )
    payload = dict(amount="17000", denom=denom, receiver=b.decode(), sender=a.decode())
    if memo:
        payload["memo"] = memo.decode()
    packet = msg(
        1,
        num(1, seq)
        + msg(2, PORT)
        + msg(3, src)
        + msg(4, PORT)
        + msg(5, dst)
        + msg(
            6,
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(),
        )
        + msg(7)
        + num(8, timeout),
    )
    h = num(2, 1)
    return [
        send(
            a,
            denom=token,
            chan=src,
            amount=b"17000",
            recipient=b,
            timeout=timeout,
            memo=memo,
        ),
        relay(b"RecvPacket", packet + msg(2, proof) + msg(3, h) + msg(4, relayer)),
        relay(
            b"Acknowledgement",
            packet
            + msg(2, b'{"result":"AQ=="}')
            + msg(3, proof)
            + msg(4, h)
            + msg(5, relayer),
        ),
        relay(
            b"Timeout", packet + msg(2, proof) + msg(3, h) + num(4, 1) + msg(5, relayer)
        ),
    ]


def scenario(a, b, keys, tx, legacy):
    items = handshake(a) + payments(a, b)[:3]
    returning = payments(b, a, returning=True)[:3]

    def probes(h):
        return [
            msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels")),
            msg(
                6,
                msg(1, msg(1, b"utia"))
                + msg(2, b"/ibc.applications.transfer.v1.Query/TotalEscrowForDenom"),
            ),
            *[
                msg(
                    6,
                    msg(1, msg(1, who))
                    + msg(2, b"/cosmos.bank.v1beta1.Query/AllBalances"),
                )
                for who in (a, b)
            ],
        ]

    return (
        [
            [],
            *[[tx(0, i, it)] for i, it in enumerate(items)],
            *[[tx(1, i, it)] for i, it in enumerate(returning)],
        ],
        [0] * (len(items) + len(returning)),
        probes,
    )


def failures(a, b, keys, tx, legacy):
    init, attempt, ack, confirm = handshake(a)
    pay, recv, settle, _ = payments(a, b)
    _, bad_recv, bad_settle, _ = payments(a, b, proof=b"wrong")
    _, mismatch, _, _ = payments(a, b, timeout=1900000000000000001)
    cases = [
        (attempt, 30),
        (init, 0),
        (handshake(a, proof=b"bad")[1], 2),
        (attempt, 0),
        (ack, 0),
        (confirm, 0),
        (recv, 30),
        (pay, 0),
        (bad_recv, 2),
        (mismatch, 30),
        (settle, 30),
        (recv, 0),
        (recv, 0),
        (bad_settle, 2),
        (settle, 0),
        (settle, 0),
    ]
    return (
        [[], *[[tx(0, i, item)] for i, (item, _) in enumerate(cases)]],
        [code for _, code in cases],
        lambda h: [],
    )


def deadlines(a, b, keys, tx, legacy):
    deadline = (1792048764 if legacy else 1791955783) * 10**9
    pay, recv, ack, timeout = payments(a, b, deadline)
    bad = payments(a, b, deadline, proof=b"wrong")[3]
    initial = [[tx(0, i, it)] for i, it in enumerate(handshake(a) + [pay])]
    # The packet is received in a discarded transaction branch when the
    # second message fails. The timeout must still prove no receipt.
    return (
        [
            [],
            *initial,
            [tx(0, 5, recv, timeout)],
            [],
            [tx(0, 6, bad)],
            [tx(0, 7, timeout)],
            [tx(0, 8, timeout)],
        ],
        [0] * 5 + [39, 2, 0, 0],
        lambda h: [],
    )


def received(a, b, keys, tx, legacy):
    deadline = (1792048764 if legacy else 1791955783) * 10**9
    pay, recv, ack, timeout = payments(a, b, deadline)
    items = handshake(a) + [pay, recv]
    return (
        [
            [],
            *[[tx(0, i, it)] for i, it in enumerate(items)],
            [],
            [tx(0, 6, timeout)],
            [tx(0, 7, ack)],
        ],
        [0] * 6 + [31, 0],
        lambda h: [],
    )


def unauthorized(a, b, keys, tx, legacy):
    return [[], [tx(0, 0, handshake(a)[0])]], [29], lambda h: []


def batch(a, b, keys, tx, legacy):
    items = handshake(a) + payments(a, b)[:3]
    return [[], [tx(0, 0, *items, gas=900000)]], [0], lambda h: []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, unauthorized)
        for run in (scenario, failures, deadlines, received, batch):
            # celestia-rs shortens the texts of refused localhost proofs.
            go = run in (failures, deadlines, received)
            name = f"localhost-{run.__name__}" if go else None
            compare(net, run, configure, recorded=name)
