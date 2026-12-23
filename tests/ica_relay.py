"""Execute IBC actions under ICA ownership and compare committed keeper state."""

import json
from base64 import b64encode

from channel_handshake import handshake as channel
from connection_handshake import handshake as connection
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_execution import as_json
from ica_packets import receive
from ica_upgrade import HOST, NOW, host, version
from protocol import fields, msg, num
from signed_client_errors import SOLO
from signed_forwarding import setup
from signed_prune import prune
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send


def enc(raw):
    return b64encode(raw).decode()


def run(net, text, nested, depth=0):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        if text:
            g["ibc"]["channel_genesis"]["channels"][-1]["version"] = version(
                b, "proto3json"
            ).decode()
        state = g["interchainaccounts"]["host_genesis_state"]
        state["params"]["allow_messages"] = ["*"]
        state["interchain_accounts"] = [
            {
                "connection_id": "connection-0",
                "port_id": "icacontroller-owner",
                "account_address": b.decode(),
            }
        ]

    def scenario(a, b, keys, tx, legacy):
        expanded = {}

        def bind(item, **args):
            expanded[item] = {
                "@type": dict(fields(item))[1].decode(),
                "signer": b.decode(),
                **args,
            }
            return item

        def packet(*items):
            if text:
                raw = json.dumps(
                    {
                        "messages": [
                            expanded[x] if x in expanded else as_json(x) for x in items
                        ]
                    }
                ).encode()
            else:
                raw = b"".join(msg(1, x) for x in items)
            return b'{"type":1,"data":"' + b64encode(raw) + b'"}'

        def inner(seq, *items):
            payload = packet(*items)
            raw = receive(key, b, seq + 7, seq, payload)
            data = dict(fields(dict(fields(raw))[2]))
            return bind(
                raw,
                packet={
                    "sequence": str(seq + 7),
                    "source_port": "icacontroller-owner",
                    "source_channel": "channel-8",
                    "destination_port": "icahost",
                    "destination_channel": "channel-2",
                    "data": enc(payload),
                    "timeout_height": {},
                    "timeout_timestamp": "1900000000000000000",
                },
                proof_commitment=enc(data[2]),
                proof_height={"revision_height": "1"},
            )

        pay = send(b, a, 100)
        over = send(b, a, 2000000)
        if depth:
            item = pay
            for seq in range(depth, 2, -1):
                item = inner(seq, item)
            # Roll back the inner transfer and all nested receipts, then
            # retry the same signed packets starting at sequence two.
            batches = [(1, [inner(2, item), over]), (2, [item])]
        elif nested:
            batches = [
                (1, [inner(2, pay), over]),
                (2, [inner(3, pay)]),
                (4, [inner(5, over)]),
                (6, [inner(7, inner(8, pay))]),
                (9, [pay]),
            ]
        else:
            pub = key.public_key().public_bytes_raw()
            pk = any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, pub))
            state = msg(1, pk) + num(3, 10)
            cons = {
                "public_key": {
                    "@type": "/cosmos.crypto.ed25519.PubKey",
                    "key": enc(pub),
                },
                "timestamp": "10",
            }
            cs = any_msg(SOLO + b"ClientState", num(1, 1) + msg(3, state))
            initial = any_msg(SOLO + b"ConsensusState", state)
            create = bind(
                any_msg(
                    b"/ibc.core.client.v1.MsgCreateClient",
                    msg(1, cs) + msg(2, initial) + msg(3, b),
                ),
                client_state={
                    "@type": (SOLO + b"ClientState").decode(),
                    "sequence": "1",
                    "consensus_state": cons,
                },
                consensus_state={"@type": (SOLO + b"ConsensusState").decode(), **cons},
            )
            start = bind(
                connection(key, b, False)[0],
                client_id="06-solomachine-0",
                counterparty={
                    "client_id": "07-tendermint-3",
                    "prefix": {"key_prefix": enc(b"ibc")},
                },
            )
            open_channel = bind(
                channel(key, b, False)[0],
                port_id="transfer",
                channel={
                    "state": "STATE_INIT",
                    "ordering": "ORDER_UNORDERED",
                    "counterparty": {"port_id": "transfer"},
                    "connection_hops": ["connection-0"],
                    "version": "ics20-1",
                },
            )

            def clean(n):
                return bind(
                    prune(b, n), port_id="icahost", channel_id="channel-2", limit=str(n)
                )

            batches = list(
                enumerate(
                    [
                        [create, over],
                        [create],
                        [start, over],
                        [start],
                        [open_channel, over],
                        [open_channel],
                        [clean(0)],
                        [clean(1)],
                        [create, start, open_channel],
                        [pay],
                    ],
                    1,
                )
            )

        def query(path, raw):
            return msg(6, msg(1, raw) + msg(2, b"/ibc.core." + path))

        probes = [
            query(b"channel.v1.Query/" + name, HOST)
            for name in (b"NextSequenceReceive", b"PacketAcknowledgements")
        ]
        for i in (1, 2):
            probes.extend(
                [
                    query(
                        b"client.v1.Query/ClientState",
                        msg(1, f"06-solomachine-{i}".encode()),
                    ),
                    query(
                        b"connection.v1.Query/Connection",
                        msg(1, f"connection-{i}".encode()),
                    ),
                    query(
                        b"channel.v1.Query/Channel",
                        msg(1, b"transfer") + msg(2, f"channel-{i + 2}".encode()),
                    ),
                ]
            )
        gas = 7000000 if depth else 600000
        return (
            [[]]
            + [
                [tx(0, i, receive(key, a, seq + 7, seq, packet(*items)), gas=gas)]
                for i, (seq, items) in enumerate(batches)
            ],
            [0] * len(batches),
            lambda h: probes,
        )

    records = compare(net, scenario, configure)
    acks = [
        json.loads(dict(fields(attr))[2])
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, result in fields(next(fields(r))[1])
        if tag == 2
        for k, event in fields(result)
        if k == 7 and b"write_acknowledgement" in event
        for field, attr in fields(event)
        if field == 2 and dict(fields(attr))[1] == b"packet_ack"
    ]
    if depth:
        assert len(acks) == depth and "error" in acks[0]
        assert all("result" in ack for ack in acks[1:])
        return
    expected = [1, 2, 4, 5, 6, 7, 8] if nested else [1, 3, 5, 8, 9]
    assert len(acks) == (9 if nested else 10)
    assert [i for i, ack in enumerate(acks) if "result" in ack] == expected, acks


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, False, True, depth=11)
        run(net, True, True, depth=10)
        for text in (False, True):
            for nested in (False, True):
                run(net, text, nested)
