"""Compare the first failing IBC operation at every signed gas boundary."""

from gas_steps import isolated, walk
from protocol import msg, num
from signed_client_errors import execution
from signed_spend import any_msg
from signed_transfer_errors import configure, send
from wide_ibc import VOUCHER, N, setup


def transfers(net):
    for settings, denom in [(configure, b"utia"), (setup, VOUCHER.encode())]:
        a, _, check = isolated(net, settings)
        item = send(a, denom, b"5" if settings == configure else str(N).encode())
        walk(net, denom[:4], check, item)


def channel(net):
    a, _, check = isolated(net, configure)
    ch = (
        num(1, 1)
        + num(2, 1)
        + msg(3, msg(1, b"transfer"))
        + msg(4, b"connection-0")
        + msg(5, b"ics20-1")
    )
    item = any_msg(
        b"/ibc.core.channel.v1.MsgChannelOpenInit",
        msg(1, b"transfer") + msg(2, ch) + msg(3, a),
    )
    walk(net, "channel", check, item)


def clients(net):
    a, b, check = isolated(net)
    # Reuse the two valid create-client cases from the rejection corpus.
    cases, codes, _ = execution(
        a, b, None, lambda who, seq, item: item, net == "v9-empty"
    )
    solo, tm = [item for (item,), code in zip(cases, codes, strict=True) if not code]
    walk(net, "solo", check, solo)
    walk(net, "tendermint", check, tm)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        transfers(net)
        channel(net)
        clients(net)
