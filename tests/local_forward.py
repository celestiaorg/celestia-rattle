"""Delay the incoming acknowledgement until the forwarded packet settles."""

from hashlib import sha256
import json
from localhost_packets import configure, handshake, payments
from signed_scenario import compare
from signed_check import bech32
from signed_redelegation import history
from protocol import fields, msg, num


def at(net, h):
    block = dict(fields(next(fields(history(net)[2 * h - 1]))[1]))
    t = dict(fields(block[6]))
    return t[1] * 10**9 + t.get(2, 0)


def run(net, delay=None):
    sent = at(net, 7)

    def scenario(a, b, keys, tx, legacy):
        md = dict(receiver=b.decode(), port="transfer", channel="channel-1")
        if delay is not None:
            md.update(timeout=delay, retries=1)
        memo = json.dumps(dict(forward=md), separators=(",", ":")).encode()
        pay, recv, ack, _ = payments(a, b, memo=memo)
        seed = sha256(b"packetfowardmiddleware").digest() + b"channel-1/" + a
        origin = bech32(sha256(seed).digest()[:20])
        _, deliver, finish, _ = payments(
            origin, b, timeout=sent + 600 * 10**9, returning=True, relayer=a
        )
        if delay is not None:
            # Block 9 is too late for sequence 1. The replacement packet
            # uses a new sequence and a fresh deadline based on block 9.
            ns = 4_500_000_000
            timeout = payments(origin, b, timeout=sent + ns, returning=True, relayer=a)[
                3
            ]
            _, deliver, finish, _ = payments(
                origin, b, timeout=at(net, 9) + ns, returning=True, relayer=a, seq=2
            )
            items = handshake(a) + [pay, recv, ack, timeout, deliver, finish, ack]
        else:
            items = handshake(a) + [pay, recv, ack, deliver, finish, ack]

        def queries(h):
            if h < 6:
                return []
            return [
                msg(
                    6,
                    msg(2, b"/ibc.core.channel.v1.Query/PacketAcknowledgement")
                    + msg(1, msg(1, b"transfer") + msg(2, channel) + num(3, seq)),
                )
                for channel, seq in (
                    (b"channel-0", 1),
                    (b"channel-0", 2),
                    (b"channel-1", 1),
                )
            ] + [
                msg(
                    6,
                    msg(2, b"/cosmos.bank.v1beta1.Query/AllBalances")
                    + msg(1, msg(1, user)),
                )
                for user in (a, b, origin)
            ]

        return (
            [[], *[[tx(0, i, item, gas=500000)] for i, item in enumerate(items)]],
            [0] * 6 + [30] + [0] * (len(items) - 7),
            queries,
        )

    # celestia-rs shortens the text of a refused localhost proof.
    name = {None: "plain", 4500000000: "number"}.get(delay, "text")
    compare(net, scenario, configure, recorded=f"local-forward-{name}")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        run(net, 4500000000)
        run(net, "4.5s")
