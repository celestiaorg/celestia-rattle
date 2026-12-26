"""Warp remote transfer errors before and after escrow and dispatch."""

from import_hyper import configure, token, mid, hook, ident
from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg, coin


def scenario(a, b, keys, tx, legacy):
    def send(t=token, d=1, n=b"2", h=hook, gas=b"0", fee=coin(5), metadata=b""):
        body = msg(1, a) + msg(2, t.encode()) + num(3, d) + msg(4, mid.encode())
        for k, v in enumerate([n, h.encode(), gas, fee, metadata], 5):
            if v is not None:
                body += msg(k, v)
        return any_msg(b"/hyperlane.warp.v1.MsgRemoteTransfer", body)

    items = [
        send(t=ident(b"router_app", 1, 77)),
        send(d=999),
        send(n=None),
        send(n=b"-1"),
        send(n=b"0"),
        send(n=b"100000000"),
        send(gas=None),
        send(fee=None),
        send(metadata=b"xx"),
        send(h=ident(b"router_post_dispatch", 7)),
        send(h=ident(b"router_post_dispatch", 0, 87)),
        send(h=ident(b"router_post_dispatch", 3, 9)),
        send(h=ident(b"router_post_dispatch", 4, 9)),
        send(gas=b"-1"),
        send(),
    ]
    return (
        [[tx(0, i, item)] for i, item in enumerate(items)],
        [1, 1, 111222, 111222, 0, 5, 111222, 111222, 1, 1, 3, 1, 1, 0, 0],
        lambda h: [],
    )


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        compare(net, scenario, configure, recorded="signed-remote")
