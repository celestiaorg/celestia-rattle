"""Go duration conversion and errors in signed forwarding metadata."""

import json
from receive_tokens import run
from signed_forwarding import data


def variants(a, b):
    values = [
        ".5s",
        "1h2m3.000000001s",
        "1s500.25ms",
        "1µs",
        "2μs",
        "3us",
        "+45s",
        "-5s",
        "0",
        "1.s",
        0,
        -1,
        125.75,
        4500000000,
        2**63,
        "9223372036854775807ns",
        "-9223372036854775808ns",
        "9223372036854775808ns",
        "-9223372036854775809ns",
        "1.123456789012345678901234s",
        "0.1ns",
        "",
        "2",
        "2.3",
        "1m6",
        "1x",
        "1.2.3s",
        "1💫",
        "1h-2m",
        "x",
        "1 s",
        "-.s",
        None,
        True,
        {},
        [],
    ]
    for value in values:
        payload = json.loads(data(a, b))
        forward = dict(
            port="transfer", channel="channel-0", receiver=b.decode(), timeout=value
        )
        payload["memo"] = json.dumps(dict(forward=forward), ensure_ascii=False)
        yield json.dumps(payload, ensure_ascii=False).encode()


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, variants=lambda a, b: list(variants(a, b)))
