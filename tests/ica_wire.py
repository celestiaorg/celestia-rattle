"""Interchain account transactions in encodings that only gogoproto accepts.

The generated messages of message_fuzz.py also run as packets. A part of them
gets wire data that the protobuf library refuses in a normal transaction.
"""

from base64 import b64encode
import random
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import go_vectors
from ica_packets import NOW, host, receive, setup, version
import import_hyper
from message_fuzz import TYPES, Generator
from protocol import fields, frame, msg, num
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send


def wide(n, extra=0):
    """Encode a number in ten bytes, with bits above 64."""
    return bytes((n >> 7 * i) & 127 | 128 for i in range(9)) + bytes(
        [n >> 63 & 1 | extra]
    )


GROUP = b"\xbb\x3e\x08\x01\xc4\x3e"  # field 999, closed by field 1000


def unusual(rand, raw):
    """Rewrite the top fields so that only a loose decoder accepts them."""
    out = b""
    for k, v in fields(raw):
        data = isinstance(v, bytes)
        n = k << 3 | (2 if data else 0)
        size = len(v) if data else v
        loose = [rand.random() < 0.3 for _ in range(2)]
        key = wide(n, 2 * rand.randrange(3)) if loose[0] else varint(n)
        length = wide(size, 2 * rand.randrange(3)) if loose[1] else varint(size)
        out += key + length + (v if data else b"")
        if rand.random() < 0.1:
            out += rand.choice([GROUP, b"\xb8\x3e\x01", b"\xb9\x3e" + bytes(8)])
    return out


def varint(n):
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def run(net, name, payloads, app, logs=True):
    """Run each payload in its own transaction. Return the replies."""
    key = Ed25519PrivateKey.from_private_bytes(bytes(32))

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        import_hyper.configure(g, a, b)
        state = g["interchainaccounts"]["host_genesis_state"]
        state["params"]["allow_messages"] = ["*"]
        state["interchain_accounts"] = [
            {
                "connection_id": "connection-0",
                "port_id": "icacontroller-owner",
                "account_address": b.decode(),
            }
        ]
        run.validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def scenario(a, b, keys, tx, legacy):
        cases, n = [[]], 0
        for i, (data, moves) in enumerate(payloads(a, b)):
            packet = b'{"type":1,"data":"' + b64encode(data) + b'"}'
            item = receive(key, a, 8 + n, 1 + n, packet)
            if i % 6 == 0:
                cases.append([])
            cases[-1].append(tx(0, i, item, gas=900000))
            n += moves
        return cases, None, lambda h: []

    return compare(net, scenario, configure, recorded=name, version=app, logs=logs)


def shapes(a, b):
    pay = send(b, a, 1)
    url, value = dict(fields(pay)).values()
    rand = random.Random(1)
    top = wide(10, 2) + wide(len(pay), 4) + pay
    inner = msg(1, wide(10, 126) + wide(len(url)) + url + msg(2, value))
    body = msg(1, any_msg(url, unusual(rand, value)))
    wrapped = any_msg(
        b"/cosmos.authz.v1beta1.MsgExec",
        msg(1, b) + msg(2, any_msg(url, value + GROUP)),
    )
    return [
        (data, True)
        for data in (
            top,
            inner,
            body,
            msg(1, any_msg(url, value + GROUP)),
            msg(1, any_msg(url, value) + GROUP),
            msg(1, pay) + GROUP,
            msg(1, pay) + b"\xbb\x3e",
            msg(1, any_msg(url, value + b"\xb8\x3e" + b"\xff" * 10 + b"\1")),
            msg(1, wrapped),
            msg(1, pay),
        )
    ]


def empty(a, b):
    """Return messages whose nested Any has no type."""
    gov = b"/cosmos.gov.v1.MsgSubmitProposal"
    text = msg(5, b"title") + msg(6, b"summary")
    pay = msg(2, msg(1, b"utia") + msg(2, b"5"))
    client = b"/ibc.core.client.v1.Msg"
    items = [
        any_msg(b"/cosmos.authz.v1beta1.MsgExec", msg(1, b) + msg(2)),
        any_msg(
            b"/cosmos.authz.v1beta1.MsgGrant", msg(1, b) + msg(2, a) + msg(3, msg(1))
        ),
        any_msg(
            b"/cosmos.feegrant.v1beta1.MsgGrantAllowance",
            msg(1, b) + msg(2, a) + msg(3),
        ),
        any_msg(gov, msg(1) + pay + msg(3, b) + text),
        any_msg(gov, pay + msg(3, b) + text),
        any_msg(b"/cosmos.gov.v1beta1.MsgSubmitProposal", msg(1) + pay + msg(3, b)),
        any_msg(b"/cosmos.evidence.v1beta1.MsgSubmitEvidence", msg(1, b) + msg(2)),
        any_msg(client + b"CreateClient", msg(1) + msg(2) + msg(3, b)),
        any_msg(
            client + b"UpdateClient", msg(1, b"07-tendermint-0") + msg(2) + msg(3, b)
        ),
        any_msg(
            client + b"UpgradeClient",
            msg(1, b"07-tendermint-0") + msg(2) + msg(3) + msg(6, b),
        ),
        any_msg(client + b"IBCSoftwareUpgrade", msg(1) + msg(2) + msg(3, b)),
        send(b, a, 1),
    ]
    return [(msg(1, item), True) for item in items]


def raw_text(a, b):
    """Return messages with texts that are not valid UTF-8."""
    plan = msg(1, b"\xff") + num(3, 100)
    upgrade = b"/cosmos.upgrade.v1beta1.MsgSoftwareUpgrade"
    amount = msg(1, b"utia") + msg(2, b"5") + msg(2)
    pay = msg(1, b) + msg(2, a) + msg(3, amount)
    port, channel = msg(1, b"transfer"), msg(2, b"channel-0")
    items = [
        any_msg(upgrade, msg(1, b) + msg(2, plan)),
        any_msg(upgrade, msg(1, b) + msg(2, plan + msg(5, msg(1, b"\xff")))),
        any_msg(upgrade, msg(1, b) + msg(2, plan + msg(5, msg(1, b"/x")))),
        any_msg(
            b"/ibc.applications.transfer.v1.MsgTransfer",
            port
            + channel
            + msg(3, msg(1, b"\xff") + msg(2, b"5"))
            + msg(4, b)
            + msg(5, a),
        ),
        # The empty amount does not replace the first one.
        any_msg(b"/cosmos.bank.v1beta1.MsgSend", pay),
        send(b, a, 1),
    ]
    return [(msg(1, item), True) for item in items]


def generated(seed, app, count=60, pattern="", stays=()):
    """Return messages. The packets in stays fail and must be sent again."""

    def payloads(a, b):
        make = Generator(seed, app, [a, b], run.validator)
        types = [i for i in make.types if re.search(pattern, TYPES[i][0])]
        for i in range(count):
            ty = make.pick(*types)
            url = b"/" + TYPES[ty][0].encode()
            value = make.message(ty, b)
            if make.chance(0.3):
                value = unusual(make.random, value)
            yield msg(1, any_msg(url, value)), i not in stays

    return payloads


SEEDS = {9: (2, 24, 52), 10: (7, 27), 11: (7, 27)}
GOVERNED = "gov|authz|feegrant|MsgCreate|evidence|MsgUpdateClient|Upgrade"

if __name__ == "__main__":
    for net, app in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        run(net, "ica-wire", shapes, app)
        run(net, "ica-empty", empty, app)
        run(net, "ica-raw-text", raw_text, app, "state")
        for seed in SEEDS[app]:
            run(net, f"ica-fuzz-{seed}", generated(seed, app), app, "state")
        items = generated(109, app, 60, GOVERNED)
        run(net, "ica-fuzz-governed", items, app, "state")
