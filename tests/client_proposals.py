"""Proposals with client messages whose states or headers are not complete."""

from message_fuzz import GOV
from protocol import msg, num
from proven_state import run
from signed_spend import any_msg

CORE = b"/ibc.core.client.v1.Msg"
LIGHT = b"/ibc.lightclients.tendermint.v1."
SOLO = b"/ibc.lightclients.solomachine.v3."
CLIENT = msg(1, b"07-tendermint-0")


def build(a, b, claim):
    def propose(url, body):
        item = msg(1, any_msg(CORE + url, body))
        text = msg(5, b"title") + msg(6, b"summary")
        deposit = msg(2, msg(1, b"utia") + msg(2, b"1000000"))
        body = item + deposit + msg(3, a) + text
        return any_msg(b"/cosmos.gov.v1.MsgSubmitProposal", body)

    trusted = msg(3, num(2, 5)) + msg(4)
    headers = [b"", msg(1), trusted, msg(1) + trusted, msg(1, msg(1)) + trusted]
    twice = [msg(1, b"x") + msg(2, h) + msg(3, h) for h in headers]
    signer = msg(3, GOV)
    items = [
        propose(b"UpdateClient", CLIENT + msg(2, any_msg(LIGHT + kind, body)) + signer)
        for kind, bodies in ((b"Misbehaviour", twice), (b"Header", headers))
        for body in bodies
    ]
    states = LIGHT + b"ClientState", SOLO + b"ClientState"
    key = msg(3, msg(1, msg(1, b"/cosmos.crypto.secp256k1.PubKey") + msg(2, b"")))
    for state in states:
        for kind in (LIGHT + b"ConsensusState", SOLO + b"ConsensusState"):
            body = key if state.startswith(SOLO) else b""
            pair = msg(2, any_msg(state, body)) + msg(3, any_msg(kind, b""))
            items.append(propose(b"UpgradeClient", CLIENT + pair + msg(6, GOV)))
    return items


if __name__ == "__main__":
    run("client-proposals", build)
