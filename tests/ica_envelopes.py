"""Check host unpacking budgets independently of proposal admission."""

import json
from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import NOW, host, receive, setup, version
from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send


def check(net, encoding):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        g["ibc"]["channel_genesis"]["channels"][-1]["version"] = version(
            b, encoding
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
        def wrap(*items):
            return any_msg(
                b"/cosmos.authz.v1beta1.MsgExec",
                msg(1, b) + b"".join(msg(2, v) for v in items),
            )

        def nest(n):
            item = send(b, a, 1)
            for _ in range(n):
                item = wrap(item)
            return item

        if encoding == "proto3":
            batches = [
                msg(1) * 601,
                msg(1, wrap(any_msg(b"/unregistered.Msg", b""))),
                msg(1, wrap(any_msg(b"/cosmos.crypto.ed25519.PubKey", b""))),
                msg(1, wrap(*[send(a, b, 1)] * 100)),
                msg(1, wrap(*[send(a, b, 1)] * 99)),
                msg(1, nest(10)),
                msg(1, nest(9)),
                msg(1, send(b, a, 1)),
            ]
        else:
            batches = [b'{"messages":[' + b"null," * 600 + b"null]}"]
            pay = {
                "@type": "/cosmos.bank.v1beta1.MsgSend",
                "fromAddress": b.decode(),
                "toAddress": a.decode(),
                "amount": [{"denom": "utia", "amount": "1"}],
            }

            def exec_json(items):
                return {
                    "@type": "/cosmos.authz.v1beta1.MsgExec",
                    "grantee": b.decode(),
                    "msgs": items,
                }

            def nested(n):
                inner = pay
                for _ in range(n):
                    inner = exec_json([inner])
                return inner

            for item in [
                nested(10),
                nested(9),
                exec_json([pay] * 100),
                exec_json([pay] * 99),
                pay,
            ]:
                batches.append(
                    json.dumps({"messages": [item]}, separators=(",", ":")).encode()
                )
        cases = [[]]
        for i, data in enumerate(batches):
            packet = b'{"type":1,"data":"' + b64encode(data) + b'"}'
            cases.append([tx(0, i, receive(key, a, 8 + i, 1 + i, packet), gas=700000)])
        codes = [0] * len(batches)
        if encoding == "proto3":
            client = any_msg(b"/ibc.lightclients.solomachine.v3.ClientState", b"")
            create = any_msg(b"/ibc.core.client.v1.MsgCreateClient", msg(1, client))
            n = len(batches)
            for data in [msg(1, create), msg(1, send(b, a, 1))]:
                packet = b'{"type":1,"data":"' + b64encode(data) + b'"}'
                cases.append(
                    [
                        tx(
                            0,
                            len(cases) - 1,
                            receive(key, a, 8 + n, 1 + n, packet),
                            gas=700000,
                        )
                    ]
                )
            codes.extend([111222, 0])
        return cases, codes, lambda h: []

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for encoding in ("proto3", "proto3json"):
            check(net, encoding)
