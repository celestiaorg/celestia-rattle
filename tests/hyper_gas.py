"""Walk gas boundaries across Hyperlane, Warp, auth and bank writes."""

from gas_steps import isolated, walk
from protocol import msg
from signed_spend import any_msg
import wide_igp
import wide_warp


def warp(net):
    a, b, check = isolated(net, wide_warp.setup)
    cases, _, _ = wide_warp.scenario(
        a, b, None, lambda who, seq, item: item, net == "v9-empty"
    )
    walk(net, "collateral", check, cases[0][0])


def hooks(net):
    a, b, check = isolated(net, wide_igp.configure)
    cases, _, _ = wide_igp.scenario(
        a, b, None, lambda who, seq, *items: list(items), net == "v9-empty"
    )
    items = cases[0][0] + cases[1][0] + cases[4][0]
    walk(net, "gas payment and claim", check, *items)
    walk(
        net,
        "noop",
        check,
        any_msg(b"/hyperlane.core.interchain_security.v1.MsgCreateNoopIsm", msg(1, a)),
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        warp(net)
        hooks(net)
