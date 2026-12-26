"""Reject packet data with an unknown field before a refund or a retry."""

from signed_forwarding import data, run


def payload(a, b, amount):
    return b'{"extra":"x",' + data(a, b, amount)[1:]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for timeout in (False, True):
            run(net, timeout, False, payload=payload, expected=4)
