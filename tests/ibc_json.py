"""Decode ICS-20 packets and ICS-27 metadata with the rules of jsonpb.

Only the last value of a repeated key counts, the camel-case name shadows
the original one, and null leaves a field empty.
"""

import json

from ica_upgrade import version
from protocol import msg, num
from proven_state import CHANNEL, receive, run
from signed_spend import any_msg

DEEP = b"[" * 200 + b"0" + b"]" * 200


def edits(raw, key, camel=None):
    """Put values before or after the valid members of one JSON object."""
    before = [b"1e400", DEEP, b"1", b'"x"', b"null", b'{"a":1e999}']
    after = [b"null", b"1", b"[]", b'"\\ud800"', b'"\xff"', b"1e400"]
    rows = [b'{"' + key + b'":' + v + b"," + raw[1:] for v in before]
    rows += [raw[:-1] + b',"' + key + b'":' + v + b"}" for v in after]
    if camel:
        rows += [raw[:-1] + b',"' + camel + b'":' + v + b"}" for v in before]
        rows += [b'{"' + camel + b'":' + v + b"," + raw[1:] for v in after]
        rows.append(raw.replace(b'"' + key + b'"', b'"' + camel + b'"'))
    return rows


def metadata(b):
    raw = version(b"", "proto3json")
    rows = [raw, b"null", b"{}", b"[]", b"bad", raw + b" x", b" " + raw]
    rows += edits(raw, b"tx_type", b"txType")
    rows += edits(raw, b"host_connection_id", b"hostConnectionId")
    rows += edits(raw, b"address") + edits(raw, b"extra")
    # The transaction decoder already rejects a version that is not UTF-8.
    return [row for row in rows if b"\xff" not in row]


def open_try(claim, signer, i, raw):
    owner = b"icacontroller-%d" % i
    port, peer = b"icahost", b"channel-%d" % (100 + i)

    def end(state, cp, hop):
        return num(1, state) + num(2, 2) + msg(3, cp) + msg(4, hop)

    state = end(1, msg(1, port), b"connection-4") + msg(5, raw)
    proof, height = claim(b"channelEnds/ports/" + owner + b"/channels/" + peer, state)
    local = end(2, msg(1, owner) + msg(2, peer), b"connection-0")
    body = msg(1, port) + msg(3, local) + msg(4, raw)
    body += msg(5, proof) + msg(6, height) + msg(7, signer)
    return any_msg(CHANNEL + b"ChannelOpenTry", body)


def channels(a, b, claim):
    return [open_try(claim, a, i, raw) for i, raw in enumerate(metadata(b))]


def packets(a, b, claim):
    data = dict(denom="stake", amount="7", sender="s", receiver=a.decode())
    raw = json.dumps(data).encode()
    rows = [raw, b"null", b"{}", b"[]", raw + b" 1e500"]
    for key in (b"sender", b"memo", b"amount", b"extra", b"Sender"):
        rows += edits(raw, key)
    return [receive(claim, a, i, row) for i, row in enumerate(rows, 1)]


def host(g, a, b):
    params = dict(host_enabled=True, allow_messages=["*"])
    g["interchainaccounts"]["host_genesis_state"].update(port="icahost", params=params)


if __name__ == "__main__":
    query = msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels"))
    run("ibc-json-metadata", channels, host, [query])
    run("ibc-json-packets", packets)
