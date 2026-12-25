"""Compare Go JSON string decoding inside signed ICS20 packet data."""

import json

from receive_tokens import run
from signed_forwarding import data


def variants(a, b):
    payloads = []
    for key in ("memo", "receiver", "sender", "denom"):
        for raw in (
            b"\xe2\x82",
            b"\xf0\x90\x80",
            b"\xe0\xa0x",
            b"\xf0\x90\x80\\u0041",
            b"\\ud800\\u0041",
            b"\\udc00",
            b"\\ud834\\udd1e",
        ):
            obj = json.loads(data(a, b))
            obj[key] = "REPLACE"
            payloads.append(json.dumps(obj).encode().replace(b"REPLACE", raw))
    return payloads


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, variants=variants)
