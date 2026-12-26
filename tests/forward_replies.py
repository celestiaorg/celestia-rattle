"""Settle forwarded packets with unusual acknowledgements and closed channels.

The fixtures come from Go celestia-app (see go_vectors.py).
"""

from signed_forwarding import run


def refund_channel(state):
    def edit(channels):
        channels[1]["state"] = "STATE_" + state

    return edit


CASES = {
    "null-result": dict(ack=b'{"result":null}'),
    "null-result-kept": dict(ack=b'{"result":null}', nonrefundable=True),
    "null-result-transfer": dict(ack=b'{"result":null}', forwarded=False),
    "bad-packet": dict(ack=b"nul", payload=lambda a, b, n: b"no packet"),
    "bad-ack": dict(ack=b"nul"),
    "closed": dict(ack=b'{"result":"AQ=="}', channels=refund_channel("CLOSED")),
    "closed-refund": dict(channels=refund_channel("CLOSED")),
    "closed-timeout": dict(timeout=True, channels=refund_channel("CLOSED")),
    "opening": dict(ack=b'{"result":"AQ=="}', channels=refund_channel("TRYOPEN")),
    "flushing": dict(channels=refund_channel("FLUSHING")),
}


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        for name, options in CASES.items():
            options = dict(timeout=False, nonrefundable=False) | options
            run(net, recorded=f"forward-{name}", version=version, logs=False, **options)
