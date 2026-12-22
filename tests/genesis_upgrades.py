"""Resolve IBC upgrade messages against restored channel capabilities."""

from genesis_transfers import run
from protocol import msg, num
from signed_spend import any_msg


def config(g, a):
    g["capability"].update(
        index="3",
        owners=[
            {
                "index": str(i),
                "index_owners": {
                    "owners": [
                        {
                            "module": m,
                            "name": f"capabilities/ports/{port}/channels/channel-0",
                        }
                        for m in ("ibc", port)
                    ]
                },
            }
            for i, port in enumerate(("transfer", "icahost"), 1)
        ],
    )


def cases(sender, recipient, create):
    hop = "connection-0"
    height = {"revision_height": "1"}
    fields = {"ordering": "ORDER_ORDERED", "connection_hops": [hop], "version": "v"}
    raw = num(1, 2) + msg(2, hop.encode()) + msg(3, b"v")
    upgrade = {"fields": fields, "timeout": {"height": height}}
    up = msg(1, raw) + msg(2, msg(1, num(2, 1)))

    def request(port, method):
        url = "/ibc.core.channel.v1.MsgChannelUpgrade" + method
        item = {
            "@type": url,
            "port_id": port,
            "channel_id": "channel-0",
            "signer": sender.decode(),
            "proof_height": height,
        }
        body = msg(1, port.encode()) + msg(2, b"channel-0")
        if method == "Try":
            item.update(
                proposed_upgrade_connection_hops=[hop],
                counterparty_upgrade_fields=fields,
                counterparty_upgrade_sequence="1",
            )
            body += msg(3, hop.encode()) + msg(4, raw) + num(5, 1)
            i = 6
        elif method == "Open":
            item.update(
                counterparty_channel_state="STATE_OPEN",
                counterparty_upgrade_sequence="1",
            )
            body += num(3, 3) + num(4, 1)
            i = 5
        elif method == "Cancel":
            item.update(error_receipt={"sequence": "1", "message": "bad"})
            body += msg(3, num(1, 1) + msg(2, b"bad"))
            i = 4
        elif method == "Timeout":
            item.update(
                counterparty_channel={"state": "STATE_OPEN", "counterparty": {}}
            )
            body += msg(3, num(1, 3) + msg(3))
            i = 4
        else:
            i = 4
            if method == "Confirm":
                item.update(counterparty_channel_state="STATE_FLUSHING")
                body += num(3, 5)
                i += 1
            item.update(counterparty_upgrade=upgrade)
            body += msg(i - 1, up)
        item["proof_error_receipt" if method == "Cancel" else "proof_channel"] = "YQ=="
        body += msg(i, b"a")
        if method in ("Try", "Ack", "Confirm"):
            item["proof_upgrade"] = "YQ=="
            i += 1
            body += msg(i, b"a")
        body += msg(i + 1, num(2, 1)) + msg(i + 2, sender)
        return item, any_msg(url.encode(), body)

    return [
        (port + method, [[create, request(port, method)]], False)
        for port in ("transfer", "icahost")
        for method in ("Try", "Ack", "Confirm", "Open", "Cancel", "Timeout")
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)
        run(net, cases, config)
