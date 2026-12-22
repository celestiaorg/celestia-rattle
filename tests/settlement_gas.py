"""Meter authenticated acknowledgements, refunds, and packet forwarding."""

from signed_forwarding import run

if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for ack in [b'{"result":"AQ=="}', b'{"error":"refund"}', None]:
            run(net, False, False, direct_ack=ack, sweep=True)
        run(net, True, True, sweep=True)
        run(net, True, True, sweep=True, on_close=True)
