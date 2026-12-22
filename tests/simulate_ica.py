"""Simulate safe module queries and host channel upgrades on committed state."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import NOW, actions, host
from protocol import msg, fields
from safe_queries import request
from signed_forwarding import setup
from signed_scenario import compare
from simulate_devnets import queries
from test_bank import send


def run(net):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):
        account = (b"/cosmos.auth.v1beta1.Query/Account", msg(1, a))
        balance = (b"/cosmos.bank.v1beta1.Query/Balance", msg(1, b) + msg(2, b"utia"))
        params = (b"/cosmos.bank.v1beta1.Query/Params", b"")
        move = send(a, b, 10)
        first, second, third = actions(key, a, b, "open")
        stale = actions(key, a, b, "open", sequence=34, offset=5, reverse=True)[0]
        scenarios = [
            [
                [request(a, account)],
                [request(a, balance, params, account)],
                [move, request(a, balance)],
                [first],
                [move, first],
                [first, second],
                [first, second, third],
            ],
            [[second], [request(a, account, params), second]],
            [[third], [request(a, balance)]],
            [[stale]],
        ]

        def probe(h):
            if h > len(scenarios):
                return []
            return [
                q
                for group in scenarios[h - 1]
                for q in list(queries(tx(0, h - 1, *group, gas=1000000))) * 2
            ]

        return (
            [[], [tx(0, 0, first)], [tx(0, 1, second)], [tx(0, 2, third)]],
            [0, 0, 0],
            probe,
        )

    records = compare(net, scenario, configure)
    replies = [
        dict(fields(next(fields(r))[1]))
        for q, r, _ in records
        if next(fields(q))[0] == 6
    ]
    assert len(replies) == 48
    for i in range(0, len(replies), 4):
        assert replies[i : i + 2] == replies[i + 2 : i + 4]
        assert all(r.get(7) for r in replies[i : i + 2]), (i, replies[i].get(3))
    print(net, len(replies), "ICA simulation replies")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
