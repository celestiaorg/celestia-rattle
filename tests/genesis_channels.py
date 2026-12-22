"""Channel routing before transfer and ICA bind their genesis ports."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from gas_steps import isolated
from genesis_transfers import run
from protocol import msg, num
from signed_forwarding import setup
from signed_spend import any_msg


def cases(sender, recipient, create):
    def channel(method, port="transfer"):
        url = "/ibc.core.channel.v1.MsgChannel" + method
        item = {"@type": url, "port_id": port, "signer": sender.decode()}
        body = msg(1, port.encode())
        if method in ("OpenInit", "OpenTry"):
            trying = method == "OpenTry"
            peer = {"port_id": "transfer"}
            if trying:
                peer["channel_id"] = "channel-1"
            item["channel"] = {
                "state": "STATE_TRYOPEN" if trying else "STATE_INIT",
                "ordering": "ORDER_UNORDERED",
                "counterparty": peer,
                "connection_hops": ["connection-0"],
                "version": "ics20-1",
            }
            cp = msg(1, b"transfer") + (msg(2, b"channel-1") if trying else b"")
            raw = (
                num(1, 2 if trying else 1)
                + num(2, 1)
                + msg(3, cp)
                + msg(4, b"connection-0")
                + msg(5, b"ics20-1")
            )
            body += msg(3 if trying else 2, raw)
        else:
            item["channel_id"] = "channel-0"
            body += msg(2, b"channel-0")
        if method == "OpenAck":
            item["counterparty_channel_id"] = "channel-1"
            body += msg(3, b"channel-1")
        if method in ("OpenAck", "OpenTry"):
            item["counterparty_version"] = "ics20-1"
            body += msg(4, b"ics20-1")
        signer = 3
        if method not in ("OpenInit", "CloseInit"):
            k = 5 if method in ("OpenTry", "OpenAck") else 3
            item[
                {
                    "OpenTry": "proof_init",
                    "OpenAck": "proof_try",
                    "OpenConfirm": "proof_ack",
                    "CloseConfirm": "proof_init",
                }[method]
            ] = "YQ=="
            item["proof_height"] = {"revision_height": "1"}
            body += msg(k, b"a") + msg(k + 1, num(2, 1))
            signer = k + 2
        return item, any_msg(url.encode(), body + msg(signer, sender))

    return [
        (port + method, [[create, channel(method, port)]], False)
        for port in ("transfer", "icahost", "other")
        for method in (
            "OpenInit",
            "OpenTry",
            "OpenAck",
            "OpenConfirm",
            "CloseInit",
            "CloseConfirm",
        )
    ]


def config(app, sender):
    paths = ["ports/transfer", "capabilities/ports/transfer/channels/channel-0"]
    app["capability"].update(
        index="3",
        owners=[
            {
                "index": str(i),
                "index_owners": {
                    "owners": [{"module": m, "name": name} for m in ["ibc", "transfer"]]
                },
            }
            for i, name in enumerate(paths, 1)
        ],
    )


def connected(g, a):
    setup(
        g,
        a,
        a,
        Ed25519PrivateKey.generate().public_key().public_bytes_raw(),
        1750000000000000000,
    )
    caps = g["capability"]
    caps["owners"].append(
        {
            "index": "3",
            "index_owners": {
                "owners": [
                    {"module": m, "name": "ports/transfer"} for m in ["ibc", "transfer"]
                ]
            },
        }
    )
    caps["index"] = "4"


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)
        run(net, lambda *args: cases(*args)[:6], config)
        run(net, lambda *args: cases(*args)[:6], connected)

        # After InitChain, the transfer capability still exists and the ICA
        # port has been bound. Check error codes, gas and rollback at height one.

        a, _, check = isolated(net, lambda app, sender, _: config(app, sender))
        expected = [3, 3, 3, 3, 8, 3, 3, 3] + [7] * 10
        for (name, rows, _), code in zip(cases(a, None, None), expected, strict=True):
            assert check(name, [rows[0][1][1]])[1] == code
