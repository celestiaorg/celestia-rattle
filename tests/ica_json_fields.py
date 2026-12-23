"""Compare JSON field resolution and bank actions on ordered ICS-27 channels."""

import json
from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import NOW, host, receive, setup, version
from signed_scenario import compare


def run(net):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        g["ibc"]["channel_genesis"]["channels"][-1]["version"] = version(
            b, "proto3json"
        ).decode()
        state = g["interchainaccounts"]["host_genesis_state"]
        state["interchain_accounts"] = [
            {
                "connection_id": "connection-0",
                "port_id": "icacontroller-owner",
                "account_address": b.decode(),
            }
        ]

    def scenario(a, b, keys, tx, legacy):
        pay = {
            "@type": "/cosmos.bank.v1beta1.MsgSend",
            "fromAddress": b.decode(),
            "toAddress": a.decode(),
            "amount": [{"denom": "utia", "amount": "7"}],
        }

        def batch(data):
            return json.dumps({"messages": [data]}, separators=(",", ":")).encode()

        raw = batch(pay)
        samples = [
            b"null",
            b'{"messages":null}',
            raw + b" junk",
            raw.replace(b'"messages"', rb'"me\u0073sages"'),
            raw.replace(b'"fromAddress"', rb'"fr\u006fmAddress"'),
            raw.replace(b'"messages":', b'"messages":false,"messages":'),
            raw.replace(b'"amount":', b'"amount":true,"amount":'),
            raw.replace(b'"fromAddress":', b'"from_address":3,"fromAddress":'),
            raw.replace(b'"amount":', b'"from_address":"x","amount":'),
            raw.replace(b'"@type":', b'"@type":"bad","@type":'),
            batch({k: v for k, v in pay.items() if k != "fromAddress"}),
            batch({**pay, "toAddress": None}),
            batch({**pay, "amount": None}),
            batch({**pay, "amount": [None]}),
            batch({**pay, "amount": [{"denom": "utia"}]}),
            batch({**pay, "amount": [{"amount": "7"}]}),
            raw,
        ]
        cases = [[]]
        for i, data in enumerate(samples):
            packet = b'{"type":1,"data":"' + b64encode(data) + b'"}'
            cases.append([tx(0, i, receive(key, a, 8 + i, 1 + i, packet), gas=700000)])
        return cases, [0] * len(samples), lambda h: []

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
