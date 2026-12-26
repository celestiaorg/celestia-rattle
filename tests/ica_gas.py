"""Stop ICA packets at each amount of gas. Go panics at the first excess read."""

import json
from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import receive
from ica_upgrade import NOW, host
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare
from test_bank import send

KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


def configure(g, a, b):
    setup(g, a, b, KEY.public_key().public_bytes_raw(), NOW)
    host(g, b)
    state = g["interchainaccounts"]["host_genesis_state"]
    state["interchain_accounts"] = [
        {
            "connection_id": "connection-0",
            "port_id": "icacontroller-owner",
            "account_address": b.decode(),
        }
    ]


def case(amount):
    def scenario(a, b, keys, tx, legacy):
        data = b64encode(msg(1, send(b, a, amount))).decode()
        text = {"type": "TYPE_EXECUTE_TX", "data": data, "memo": ""}
        item = receive(KEY, a, 8, 1, json.dumps(text).encode())
        txs = [tx(0, i, item, gas=g) for i, g in enumerate(LIMITS)]
        return [[], txs], None, lambda h: []

    return scenario


LIMITS = [*range(90000, 180000, 1000)]

if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        for name, amount in (("ica-gas", 5), ("ica-gas-refused", 5_000_000)):
            compare(net, case(amount), configure, recorded=name, version=version)
