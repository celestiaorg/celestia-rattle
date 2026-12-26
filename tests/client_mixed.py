"""Send Tendermint client messages to a solo machine, and the other way round.

Each message is also admitted and checked again, as the mempool does.
"""

import client_headers
import import_clients
from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg

CORE = b"/ibc.core.client.v1.Msg"
TM = b"/ibc.lightclients.tendermint.v1."
SOLO = b"/ibc.lightclients.solomachine.v3."
START = 1791955755
CLIENTS = b"07-tendermint-0", b"06-solomachine-1", b"09-localhost", b"06-solomachine-7"


def machine():
    """Return a valid header and valid evidence, but for the signatures."""
    key = any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, bytes(range(32))))
    header = num(1, START * 10**9) + msg(2, b"x") + msg(3, key) + msg(4, b"seed")
    parts = [
        msg(1, b"x%d" % n) + msg(2, b"path") + msg(3, b"data%d" % n) + num(4, START)
        for n in (0, 1)
    ]
    evidence = num(1, 9) + msg(2, parts[0]) + msg(3, parts[1])
    return any_msg(SOLO + b"Header", header), any_msg(SOLO + b"Misbehaviour", evidence)


def tendermint():
    """Return a header and evidence that pass their basic checks."""
    header = client_headers.valid_header()
    later = msg(3, num(2, 2))
    twice = msg(1, CLIENTS[0]) + msg(2, header) + msg(3, header + later)
    return any_msg(TM + b"Header", header), any_msg(TM + b"Misbehaviour", twice)


def configure(g, a, b):
    import_clients.configure(g, a, b)
    clients = g["ibc"]["client_genesis"]
    clients["clients"][0]["client_state"]["trusting_period"] = "400s"
    for record in clients["clients_consensus"][0]["consensus_states"]:
        record["consensus_state"]["next_validators_hash"] = bytes(32).hex()


def scenario(a, b, keys, tx, legacy):
    items = [
        any_msg(CORE + b"UpdateClient", msg(1, client) + msg(2, body) + msg(3, a))
        for client in CLIENTS
        for body in (*machine(), *tendermint())
    ]
    txs = [tx(0, n, item) for n, item in enumerate(items)]

    def probe(h):
        # Block h holds h transactions in total, so this is the next sequence.
        for item in items:
            raw = tx(0, h, item)
            yield from (msg(8, msg(1, raw) + num(2, again)) for again in (0, 1))

    return [[raw] for raw in txs], None, lambda h: list(probe(h)) if h == 1 else []


if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        compare(net, scenario, configure, recorded="client-mixed", version=version)
