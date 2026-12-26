"""Transactions that Go v11 keeps out of its mempool and its proposals.

A gas limit too low for the number of messages, many module queries in one
message, and messages that Go builds could execute differently. A block that
holds them remains valid, so ProcessProposal accepts them.
"""

import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import NOW, receive, setup
from proposal_limits import process
from protocol import fields, msg, num
from signed_redelegation import history
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send

EXEC = b"/cosmos.authz.v1beta1.MsgExec"
SAFE = b"/ibc.applications.interchain_accounts.host.v1.MsgModuleQuerySafe"
TARGET = '"receiver":"r","port":"transfer","channel":"channel-7"'


def forward(extra="", target=TARGET, outer=""):
    return '{"forward":{' + target + extra + "}" + outer + "}"


def nested(depth, a='{"a":', z="}"):
    return a * depth + "1" + z * depth


MEMOS = [
    "",
    "hello",
    '{"forward":{"receiver":"x"',
    '[{"forward":{}}]',
    '{"wasm":{}}',
    '{"forward":null}',
    '{"forward":5}',
    '{"forward":[]}',
    '{"forward":{}}',
    '{"Forward":{}}',
    '{"for_ward":{}}',
    '{"forward":null,"Forward":{}}',
    '{"forward":null,"forward":null}',
    '{"\\u0066orward":{}}',
    forward(),
    *(forward(',"timeout":' + t) for t in ('"10m"', "600000000000", "6e11", "0", "-1")),
    *(
        forward(',"timeout":' + t)
        for t in ("9223372036854774784", "9223372036854775807")
    ),
    *(
        forward(',"timeout":' + t)
        for t in ("-9223372036854775808", "-9223372036854777856")
    ),
    *(
        forward(',"timeout":' + t)
        for t in ("1e19", "1e400", "1.5", "true", "null", "{}")
    ),
    *(
        forward(',"timeout":' + t)
        for t in ('"abc"', '"9999999999h"', '"1\\u006d"', '""')
    ),
    *(
        forward(',"retries":' + r)
        for r in ("0", "255", "256", "-1", "1.5", "1e0", '"1"', "null")
    ),
    *(
        forward(',"next":' + n)
        for n in ("null", "5", "[1]", '""', '"abc"', '"[1]"', '"5"', "{}")
    ),
    *(
        forward(',"next":' + n)
        for n in ('"{}"', '" {}"', '"null"', '"\\"{}\\""', '"{\\"a\\":"')
    ),
    *(forward(',"next":' + nested(n)) for n in (14, 15, 16, 17)),
    *(forward(',"next":' + json.dumps(nested(n))) for n in (15, 16, 17)),
    forward(',"next":' + nested(20000)),
    nested(160),
    forward(',"next":{"x":{"a":1},"y":{"a":1}}'),
    forward(',"next":{"a":1,"A":2}'),
    forward(',"next":{"a":1,"a":2}'),
    forward(',"next":{"x":[{"a":1,"a":2}]}'),
    forward(',"next":"{\\"a\\":1,\\"a\\":2}"'),
    forward(',"next":{"a":1},"next":{}'),
    forward(',"Next":{"a":1},"next":{"b":2}'),
    forward(',"next":"{\\"a\\":\\"\\\\ud800\\"}"'),
    forward(',"next":"{\\"a\\":\\"\\\\ud83d\\\\ude00\\"}"'),
    forward(',"next":{"a":"\\ud800"}'),
    forward(',"next":{"a":"' + "a" * 32768 + '"}'),
    forward(',"memo":"x"'),
    forward(',"time_out":"1m"'),
    forward(',"retrieſ":1'),
    forward(outer=',"wasm":{}'),
    forward(outer=',"a":1,"a":2'),
    forward(outer=',"a":1,"A":2'),
    forward(outer=',"É":1,"é":2'),
    forward(outer=',"ß":1,"ẞ":2'),
    forward(outer=',"ı":1,"I":2'),
    forward(outer=',"o":{"a":1,"a":2}'),
    forward(outer=',"Forward":{}'),
    forward(outer=',"FORWARD":null'),
    forward(outer=',"forward":{}'),
    *(
        forward(target=f'"receiver":{r},"port":{p},"channel":{c}')
        for r, p, c in (
            ('""', '"transfer"', '"channel-7"'),
            ('"x"', '""', '"channel-7"'),
            ('"x"', '"a/b"', '"channel-7"'),
            ('"x"', '"a"', '"channel-7"'),
            ('"x"', '"tr@nsfer"', '"channel-7"'),
            ('"x"', '"' + "p" * 200 + '"', '"channel-7"'),
            ('"x"', '"transfer"', '""'),
            ('"x"', '"transfer"', '"channel/1"'),
            ('"x"', '"transfer"', "null"),
            ('"x"', "true", '"channel-7"'),
            ("5", '"transfer"', '"channel-7"'),
            ('"\\ud83d\\ude00"', '"transfer"', '"channel-7"'),
            ('"\\udc00"', '"transfer"', '"channel-7"'),
            ('"\\ude00\\ud83d"', '"transfer"', '"channel-7"'),
            ('"x\\ty\\/z\\"\\\\"', '"transfer"', '"channel-7"'),
        )
    ),
    forward(target='"port":"transfer","channel":"channel-7"'),
    forward(
        target='"receiver":"x","port":"x/y","port":"transfer","channel":"channel-7"'
    ),
    forward(target='"receiver":"x","Port":"transfer","channel":"channel-7"'),
    forward(target='"receiver":"x","\\u0070ort":"transfer","channel":"channel-7"'),
]


def ics20(memo, extra=""):
    head = '{"amount":"1","denom":"utia","receiver":"r","sender":"s"'
    return (
        head + extra + ',"memo":' + json.dumps(memo, ensure_ascii=False) + "}"
    ).encode()


def packets():
    data = [ics20(memo) for memo in MEMOS]
    data += [
        ics20("", extra)
        for extra in (',"forward":5', ',"Memo":"x"', ',"memo":"x"', ',"\\u006demo":1')
    ]
    bad = ics20(forward(',"timeout":1e19'))
    data += [b"[1]", b"", b"{", bad + b" ", bad + b"x", bad.replace(b'"r"', b'"\xff"')]
    data += [bad.replace(b'"r"', b"5"), bad.replace(b'"1"', b'"\\q"')]
    data += [ics20("a" * n) for n in (314830 - 65, 314830 - 64)]
    return data, bad


def policy(body):
    return any_msg(b"/cosmos.gov.v1.MsgUpdateParams", msg(1, b"x") + body)


def run(net, version):
    chain_key = Ed25519PrivateKey.from_private_bytes(b"\7" * 32)

    def configure(g, a, b):
        setup(g, a, b, chain_key.public_key().public_bytes_raw(), NOW)

    now = dict(fields(next(fields(history(net)[3]))[1]))[6]
    header = num(5, 2) + msg(6, now)

    def scenario(a, b, keys, tx, legacy):
        def packet(data, port=b"transfer", channel=b"channel-0"):
            item = dict(fields(receive(chain_key, a, 8, 1, data)))
            body = list(fields(item[2]))
            inner = b"".join(
                (msg(k, v) if isinstance(v, bytes) else num(k, v))
                for k, v in (
                    (k, {4: port, 5: channel}.get(k, v)) for k, v in fields(body[0][1])
                )
            )
            rest = b"".join(
                msg(k, v) if isinstance(v, bytes) else num(k, v) for k, v in body[1:]
            )
            return any_msg(b"/ibc.core.channel.v1.MsgRecvPacket", msg(1, inner) + rest)

        def execute(*items):
            return any_msg(EXEC, msg(1, a) + b"".join(msg(2, i) for i in items))

        def propose(*items, url=b"/cosmos.gov.v1.MsgSubmitProposal"):
            return any_msg(url, b"".join(msg(1, i) for i in items) + msg(3, a))

        def query(n):
            path = msg(1, b"/cosmos.bank.v1beta1.Query/AllBalances")
            return any_msg(SAFE, msg(1, a) + msg(2, path) * n)

        data, bad = packets()
        pay = send(a, b, 1)
        period = []
        for d in (b"", num(1, 1), num(2, 1), num(1, 2**64 - 1), num(1, 0)):
            period.append(policy(msg(2, msg(2, d))))
        period += [policy(b""), policy(msg(2, b""))]
        long = b"\x07\"\\'" + "é".encode() * 40
        groups = [[packet(d)] for d in data] + [
            [packet(bad, b"icahost")],
            [packet(bad, channel=long)],
            [pay, packet(bad)],
            [execute(packet(bad))],
            [propose(packet(bad))],
            [execute(execute(packet(bad)))],
            *([p] for p in period),
            [propose(period[0])],
            *([query(n)] for n in (0, 1, 2)),
            [execute(query(2))],
            [propose(query(1), query(2))],
        ]
        signed = [tx(0, 0, *group) for group in groups]
        for n, gas in (
            (1, 0),
            (2, 4999),
            (2, 5000),
            (61, 299999),
            (61, 300000),
            (61, 0),
        ):
            signed.append(tx(0, 0, *[pay] * n, gas=gas))
        signed.append(tx(0, 0, execute(*[pay] * 60), gas=300000))
        signed.append(tx(0, 0, execute(*[pay] * 60), gas=299999))
        signed.append(tx(0, 0, query(60), gas=299999))
        checks = []
        for raw in signed:
            checks.append(msg(8, msg(1, raw)))
            checks.append(msg(16, num(1, 2000000) + msg(2, raw) + header))
        checks.append(process([signed[-1]], header))
        return [[]], [], lambda h: checks

    compare(net, scenario, configure, recorded="admission-memos", version=version)


if __name__ == "__main__":
    for v in (9, 10, 11):
        run("v9-empty" if v == 9 else "empty", v)
