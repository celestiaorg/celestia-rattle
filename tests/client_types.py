"""Client messages with the state of a solo machine or the localhost client."""

from protocol import msg, num
from proven_state import run
from signed_spend import any_msg

CORE = b"/ibc.core.client.v1.Msg"
LIGHT = b"/ibc.lightclients."
TM = LIGHT + b"tendermint.v1."
SOLO = LIGHT + b"solomachine.v3."
LOCAL = LIGHT + b"localhost.v2.ClientState"


def solo_key():
    key = any_msg(b"/cosmos.crypto.secp256k1.PubKey", msg(1, b"\2" + bytes(32)))
    return msg(1, key)


def build(a, b, claim):
    machine = any_msg(SOLO + b"ConsensusState", solo_key())
    tendermint = any_msg(TM + b"ConsensusState", b"")
    items = []
    for sequence in (0, 1, 2, 3, 2**63, 2**64 - 1):
        state = any_msg(SOLO + b"ClientState", num(1, sequence) + msg(3, solo_key()))
        body = msg(1, b"07-tendermint-0") + msg(2, state) + msg(3, machine)
        body += msg(4, b"x") + msg(5, b"x") + msg(6, a)
        items.append(any_msg(CORE + b"UpgradeClient", body))
    for height in (b"", msg(1), msg(1, num(1, 1)), msg(1, num(2, 1))):
        for consensus in (b"", msg(2), msg(2, machine), msg(2, tendermint)):
            body = msg(1, any_msg(LOCAL, height)) + consensus + msg(3, a)
            items.append(any_msg(CORE + b"CreateClient", body))
    return items


def adjust(g, a, b):
    """Give the counterparty a chain ID without a revision."""
    genesis = g["ibc"]["client_genesis"]
    state = genesis["clients"][0]["client_state"]
    state["chain_id"] = "example"
    state["latest_height"]["revision_number"] = "0"
    for item in genesis["clients_consensus"][0]["consensus_states"]:
        item["height"]["revision_number"] = "0"


if __name__ == "__main__":
    run("client-types", build, adjust)
