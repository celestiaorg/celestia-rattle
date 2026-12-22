"""Exercise invalid fee allowance definitions, replacement and expiry."""

from protocol import msg, num
from signed_scenario import compare
from signed_allowances import pack
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def grant(value=None, who=b):
        return pack(
            b"MsgGrantAllowance",
            msg(1, a) + msg(2, who) + (msg(3, value) if value else b""),
        )

    def revoke(who=b):
        return pack(b"MsgRevokeAllowance", msg(1, a) + msg(2, who))

    def amount(n, denom=b"utia"):
        return msg(1, denom) + msg(2, n)

    def basic(n=b"50000", exp=None):
        return pack(
            b"BasicAllowance",
            msg(1, amount(n))
            + (msg(2, num(1, exp % (1 << 64))) if exp is not None else b""),
        )

    def periodic(coins=None, left=None, step=100):
        return pack(
            b"PeriodicAllowance",
            msg(1, msg(1, amount(b"50000")))
            + msg(2, num(1, step % (1 << 64)))
            + (msg(3, coins) if coins else b"")
            + (msg(4, left) if left else b"")
            + msg(5, num(1, 2000000000)),
        )

    def allowed(inner, urls=()):
        return pack(
            b"AllowedMsgAllowance",
            msg(1, inner) + b"".join(msg(2, url) for url in urls),
        )

    good = amount(b"1000")
    cases = [
        (7, grant(basic(), a)),
        (7, grant(basic(), a.upper())),
        (7, revoke(a)),
        (1, grant(basic(), b"bad")),
        (1, revoke(b"bad")),
        (38, revoke()),
        (111222, grant()),
        (111222, grant(basic(b""))),
        (10, grant(basic(b"0"))),
        (10, grant(basic(b"-1"))),
        (4, grant(basic(exp=-1))),
        (18, grant(basic(exp=1))),
        (10, grant(periodic())),
        (10, grant(periodic(amount(b"0")))),
        (10, grant(periodic(good, amount(b"-1")))),
        (10, grant(periodic(amount(b"1", b"atom")))),
        (4, grant(periodic(good, step=-1))),
        (6, grant(allowed(basic()))),
        (10, grant(allowed(basic(b"-1"), (b"x",)))),
        (0, grant(basic())),
        (18, grant(basic())),
        (0, revoke()),
        (0, grant(periodic(good, step=0))),
    ]
    raw = [tx(0, i, t) for i, (_, t) in enumerate(cases)]

    def probe(h):
        if h != 1:
            return []
        return [q for t in raw for q in [*queries(t), msg(8, msg(1, t))]]

    return (
        [[], raw + [tx(0, len(raw), send(a, b, 1))]],
        [n for n, _ in cases] + [0],
        probe,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
