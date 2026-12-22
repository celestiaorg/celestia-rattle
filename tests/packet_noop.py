"""A duplicate packet is a successful no-op in a block but redundant in the mempool."""

from protocol import msg, num
from signed_check import send
from signed_scenario import compare
from signed_spend import any_msg
from signed_transfer_errors import configure


def scenario(a, b, keys, tx, legacy):
    def packet(kind, seq):
        p = (
            num(1, seq)
            + msg(2, b"transfer")
            + msg(3, b"channel-0")
            + msg(4, b"transfer")
            + msg(5, b"channel-8")
            + msg(6, b"x")
            + msg(7)
            + num(8, 1700000000000000000)
        )
        ht = num(2, 1)
        if kind == b"Acknowledgement":
            body = msg(2, b"x") + msg(3, b"x") + msg(4, ht) + msg(5, a)
        elif kind == b"Timeout":
            body = msg(2, b"x") + msg(3, ht) + num(4, 1) + msg(5, a)
        else:
            body = msg(2, b"x") + msg(3, b"x") + msg(4, ht) + num(5, 1) + msg(6, a)
        return any_msg(b"/ibc.core.channel.v1.Msg" + kind, msg(1, p) + body)

    kinds = (b"Acknowledgement", b"Timeout", b"TimeoutOnClose")
    noop = [packet(k, 11) for k in kinds]
    wrong = [packet(k, 7) for k in kinds]

    def checks(h):
        if h != 1:
            return []
        tests = [[item] for item in noop + wrong] + [noop, [*noop, send(a, b, 1)]]
        return [msg(8, msg(1, tx(0, 0, *items)) + num(2, 1)) for items in tests]

    return (
        [[], [tx(0, i, item) for i, item in enumerate(noop + wrong)]],
        [0, 0, 0, 13, 13, 13],
        checks,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
