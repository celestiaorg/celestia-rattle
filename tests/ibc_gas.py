"""Compare the first failing IBC operation at every signed gas boundary."""

from gas_steps import isolated
from protocol import msg, num
from signed_client_errors import execution
from signed_spend import any_msg
from signed_transfer_errors import configure, send
from wide_ibc import VOUCHER, N, setup


def walk(net, title, check, item):
    limit = 55000
    for i in range(160):
        r = check(title, [item], limit)
        if r.get(1) != 11:
            assert not r.get(1), r.get(3)
            print(net, title, i + 1, limit)
            return
        assert limit < r[6]
        limit = r[6]
    raise AssertionError("no success")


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
