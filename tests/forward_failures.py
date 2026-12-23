"""Check forwarding acknowledgements and rollback with a follow-up transfer."""

import json

from receive_tokens import run as receive
from signed_forwarding import data


def run(net, mode):
    def configure(g):
        ch = g["ibc"]["channel_genesis"]
        outgoing = ch["channels"][1]
        if mode in ("host", "custom"):
            port = "icahost" if mode == "host" else "custom"
            outgoing["port_id"] = port
            for sequence in ("send_sequences", "ack_sequences", "recv_sequences"):
                ch[sequence][1]["port_id"] = port
            owners = g["capability"]["owners"][1]["index_owners"]["owners"]
            for owner in owners:
                owner["name"] = owner["name"].replace("transfer", port)
            if mode == "host":
                owners[1]["module"] = port
        if mode == "detached":
            g["capability"]["owners"][1]["index_owners"]["owners"].pop(0)
        if mode == "closed":
            outgoing["state"] = "STATE_CLOSED"
        if mode == "connection":
            outgoing["connection_hops"] = ["connection-9"]
        if mode == "sequence":
            ch["send_sequences"] = ch["send_sequences"][:1]
        if mode == "capability":
            g["capability"]["owners"].pop()
        if mode in ("send", "receive"):
            g["transfer"]["params"][mode + "_enabled"] = False

    def variants(a, b):
        def packet(amount="17000", **fields):
            md = dict(port="transfer", channel="channel-1", receiver=b.decode())
            md.update(fields)
            payload = json.loads(data(a, b, amount))
            payload["memo"] = json.dumps({"forward": md})
            return json.dumps(payload).encode()

        packets = [packet(), data(a, b)]
        if mode in ("host", "custom"):
            packets[0] = packet(port="icahost" if mode == "host" else "custom")
        if mode == "nil":
            payload = json.loads(data(a, b))
            payload["memo"] = '{"forward":{},"Forward":null}'
            return [json.dumps(payload).encode()]
        if mode == "mixed":
            packets = [
                packet(channel="channel-22"),
                packet("0"),
                packet("x"),
                packet("0017"),
                packet(timeout="-5s"),
                packet(timeout=9223372036854775807),
                *packets,
            ]
        return packets

    receive(
        net,
        variants=variants,
        customize=configure,
        codes=[111222] if mode == "nil" else None,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in (
            "nil",
            "host",
            "custom",
            "detached",
            "closed",
            "connection",
            "sequence",
            "capability",
            "send",
            "receive",
            "mixed",
        ):
            print(net, mode)
            run(net, mode)
