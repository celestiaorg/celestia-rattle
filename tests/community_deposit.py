"""Community deposits reject invalid coins before the distribution account read."""

from protocol import msg
from signed_spend import any_msg
from signed_scenario import compare
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def deposit(coins):
        amounts = b"".join(msg(1, msg(1, d) + msg(2, n)) for d, n in coins)
        return any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool", amounts + msg(2, a)
        )

    values = [
        [],
        [(b"utia", b"")],
        [(b"u", b"1")],
        [(b"utia", b"0")],
        [(b"utia", b"-1")],
        [(b"utia", b"5"), (b"atom", b"1")],
        [(b"utia", b"1"), (b"utia", b"2")],
        [(b"utia", b"999999")],
        [(b"atom", b"20"), (b"utia", b"123")],
        [(b"utia", b"012")],
    ]
    raw = [tx(0, i, deposit(coins)) for i, coins in enumerate(values)]

    def probe(h):
        q = msg(6, msg(2, b"/cosmos.distribution.v1beta1.Query/CommunityPool"))
        if h <= len(raw):
            return [q, *queries(raw[h - 1]), msg(8, msg(1, raw[h - 1]))]
        return [q]

    return (
        [[]] + [[t] for t in raw] + [[tx(0, len(raw), send(a, b, 3))]],
        [10, 111222, 10, 10, 10, 10, 10, 5, 0, 0, 0],
        probe,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
