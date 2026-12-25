"""Check numeric and nesting limits before duplicate ICS20 key selection."""

from receive_tokens import run
from signed_forwarding import data, run as callback


def variants(a, b):
    packet = data(a, b)

    def replace(raw):
        return b'{"sender":' + raw + b"," + packet[1:]

    rows = [
        replace(b"[" * depth + b"0" + b"]" * depth)
        for depth in [126, 127, 128, 129, 256]
    ]
    rows.extend(
        replace(n)
        for n in [
            b"1e308",
            b"1e309",
            b"-2e308",
            b"1e-999",
            b'{"nested":1e999}',
            b"9" * 320,
        ]
    )
    return rows + [
        packet + b" 1e500",
        packet + b"[][][]",
        replace(b"null"),
        replace(b"false"),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, variants=variants)
        for literal in (b"1e400", b"[" * 128 + b"0" + b"]" * 128):

            def payload(a, b, amount):
                return b'{"sender":' + literal + b"," + data(a, b, amount)[1:]

            for timeout in (False, True):
                callback(net, timeout, False, payload=payload, expected=4)
