"""Create a zkISM and select it without an intervening ABCI commit."""

from protocol import fields, msg, num
from signed_redelegation import history, values
from signed_scenario import compare
from signed_spend import any_msg
from signed_warp import identifier

CREATE = b"/celestia.zkism.v1.MsgCreateInterchainSecurityModule"


def fixture(net):
    for req in history(net):
        k, p = next(fields(req))
        if k != 20:
            continue
        for tx in values(p, 1):
            if CREATE not in tx:
                continue
            for item in values(dict(fields(tx))[1], 1):
                fields_by_number = dict(fields(item))
                if fields_by_number[1] == CREATE:
                    return dict(fields(fields_by_number[2]))
    raise AssertionError(net)


def scenario(a, b, keys, tx, legacy):
    source = fixture(("v9-" if legacy else "") + "zkism-forwarding")
    create = any_msg(
        CREATE, msg(1, a) + b"".join(msg(k, source[k]) for k in range(2, 7))
    )

    def mailbox(i):
        return any_msg(
            b"/hyperlane.core.v1.MsgCreateMailbox",
            msg(1, a) + num(2, 17) + msg(3, identifier(b"router_ism", 42, i)),
        )

    return (
        [
            [tx(0, 0, create, mailbox(0))],
            [tx(0, 1, create), tx(0, 2, mailbox(1))],
            [tx(0, 3, create, mailbox(7))],
            [tx(0, 4, mailbox(2))],
        ],
        [0, 0, 0, 1, 1],
        lambda h: [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
