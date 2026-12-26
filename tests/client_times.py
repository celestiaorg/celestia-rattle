"""Clients whose consensus time does not fit in 64 bits of nanoseconds.

The creator of a client chooses this time. Go reduces it to 64 bits before it
compares it with the timeout of a packet.
"""

from protocol import msg, num
from proven_state import CHANNEL, run
from signed_spend import any_msg, coin

TIMES = (
    "2262-04-11T23:47:16.854775807Z",
    "2262-04-11T23:47:16.854775808Z",
    "2554-07-21T23:34:33.709551615Z",
    "2554-07-21T23:34:33.709551616Z",
    "2700-01-01T00:00:00Z",
    "9999-12-31T23:59:59.999999999Z",
)


def scenario(time):
    def build(a, b, claim):
        proof, height = claim(
            b"nextSequenceRecv/ports/transfer/channels/channel-8", b"x"
        )
        items = []
        for late in (1, 2**62, 2**63 - 1, 2**63, 2**64 - 1):
            items.append(
                any_msg(
                    b"/ibc.applications.transfer.v1.MsgTransfer",
                    msg(1, b"transfer")
                    + msg(2, b"channel-0")
                    + msg(3, coin(5))
                    + msg(4, a)
                    + msg(5, b"x")
                    + num(7, late),
                )
            )
            packet = (
                num(1, 9)
                + msg(2, b"transfer")
                + msg(3, b"channel-0")
                + msg(4, b"transfer")
                + msg(5, b"channel-8")
                + msg(6, b"{}")
                + num(8, late)
            )
            items.append(
                any_msg(
                    CHANNEL + b"Timeout",
                    msg(1, packet)
                    + msg(2, proof)
                    + msg(3, height)
                    + num(4, 1)
                    + msg(5, a),
                )
            )
        return items

    def adjust(g, a, b):
        for client in g["ibc"]["client_genesis"]["clients_consensus"]:
            for state in client["consensus_states"]:
                state["consensus_state"]["timestamp"] = time

    return build, adjust


if __name__ == "__main__":
    for i, time in enumerate(TIMES):
        run(f"client-times-{i}", *scenario(time))
