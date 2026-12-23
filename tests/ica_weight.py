"""Compare ICA executable-message counts at the CheckTx limit."""

from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import NOW, host, receive, setup, version
from proposal_limits import process
from protocol import fields, msg, num
from signed_redelegation import history
from signed_scenario import compare


def check(encoding):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        g["ibc"]["channel_genesis"]["channels"][-1]["version"] = version(
            b, encoding
        ).decode()

    if encoding == "proto3":
        many = msg(1) * 599
        samples = [
            (many, False),
            (many + msg(1), True),
            (num(2**31 - 1, 1) + many, False),
            (msg(2**29) + msg(1) * 600, True),
            (num(2**31, 1), True),
            (num(1, 7) + many, False),
            (many + b"\x0b\x0c", True),
        ]
    else:
        many = b"[" + b"{}," * 599 + b"null]"
        samples = [
            (b'{"messages":' + many + b"}", True),
            (rb'{"me\u0073sages":' + many + b"}", True),
            (rb'{"me\u017fsages":' + many + b"}", True),
            (b'{"messages":' + many + b',"MESSAGES":null}', False),
            (b'{"messages":true,"MESSAGES":null}', True),
            (b'{"messages":[{"k":"\\q"}]}', True),
            (b'{"k":' + b"[" * 9999 + b"]" * 9999 + b"}", False),
            (b'{"k":' + b"[" * 10000 + b"]" * 10000 + b"}", True),
        ]

    packets = [
        (b'{"type":1,"data":"' + b64encode(data) + b'"}', reject)
        for data, reject in samples
    ]
    over = packets[1][0][:-1]
    packets.extend(
        [
            (over + rb',"memo":"\q"}', False),
            (over + b',"memo":' + b"[" * 800 + b"]" * 800 + b',"memo":null}', True),
            (over + b"} trailing data", True),
        ]
    )
    packets.append((packets[1][0], True))
    now = dict(fields(next(fields(history("empty")[3]))[1]))[6]
    header = num(5, 2) + msg(6, now)

    def scenario(a, b, keys, tx, legacy):
        checks = []
        for i, (packet, _) in enumerate(packets):
            any_msg = receive(key, a, 8, 1, packet)
            if i + 1 == len(packets):
                item = dict(fields(any_msg))
                any_msg = msg(1, item[1]) + msg(2, num(2**31 - 1, 1) + item[2])
            signed = tx(0, 0, any_msg)
            checks.extend(
                [
                    msg(8, msg(1, signed)),
                    msg(16, num(1, 2000000) + msg(2, signed) + header),
                    process([signed], header),
                ]
            )
        return [[]], [], lambda h: checks

    results = compare("empty", scenario, configure)
    for (_, raw, _), (_, reject) in zip(results[3::3], packets, strict=True):
        assert (dict(fields(next(fields(raw))[1])).get(1) == 11143) == reject, raw[:90]


if __name__ == "__main__":
    for encoding in ("proto3", "proto3json"):
        check(encoding)
