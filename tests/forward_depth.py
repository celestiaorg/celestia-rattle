"""Compare forwarding decisions at Go's JSON depth boundary."""

import json
from protocol import fields
from receive_tokens import run
from signed_forwarding import data


def variants(a, b):
    header = json.dumps(dict(port="transfer", channel="channel-0", receiver=b.decode()))

    def deep(n):
        return "[" * n + "1.50" + "]" * n

    memos = [
        '{"forward":' + header + ',"extra":' + deep(n) + "}"
        for n in (63, 64, 65, 9999, 10000)
    ] + [
        '{"forward":' + header[:-1] + ',"next":{"data":' + deep(n) + "}}}"
        for n in (64, 9997, 9998)
    ]
    return [json.dumps(dict(json.loads(data(a, b)), memo=m)).encode() for m in memos]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = run(net, variants=variants, gas=2000000)
        forwarded = [
            b"send_packet" in x
            for q, r, d in records
            if next(fields(q))[0] == 20
            for k, x in fields(next(fields(r))[1])
            if k == 2
        ]
        assert forwarded == [True] * 4 + [False, True, True, False], forwarded
