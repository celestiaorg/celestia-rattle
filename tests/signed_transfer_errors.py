"""ICS20 rejection order, failed execution, and full-balance escrow."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from signed_transfer_auth import TRANSFER, MAX
from signed_forwarding import setup


def send(
    a,
    denom=b"utia",
    amount=b"5",
    port=b"transfer",
    chan=b"channel-0",
    recipient=b"b",
    memo=b"",
    timeout=1900000000000000000,
):
    coin = msg(1, denom) + msg(2, amount)
    body = (
        msg(1, port)
        + msg(2, chan)
        + msg(3, coin)
        + msg(4, a)
        + msg(5, recipient)
        + msg(6)
        + num(7, timeout)
        + msg(8, memo)
    )
    return any_msg(TRANSFER, body)


def scenario(a, b, keys, tx, legacy):
    items = []
    codes = []

    def add(code, **kw):
        items.append(tx(0, 0, send(a, **kw)))
        codes.append(code)

    add(2, port=b" ")
    add(2, chan=b"short")
    add(6, denom=b"xx")
    add(6, amount=b"")
    add(6, amount=b"-1")
    add(3, amount=b"0")
    add(5, recipient=b" ")
    add(5, recipient=b"x" * 2049)
    add(11, memo=b"x" * 32769)
    for d in [b"ibc", b"ibc/"]:
        add(3, denom=d)
    for d in [b"ibc/1234", b"ibc/1", b"ibc/yy"]:
        add(1, denom=d)
    return [items[i : i + 4] for i in range(0, len(items), 4)], codes, lambda h: []


def configure(g, a, b):
    setup(g, a, b, bytes(range(32)), 1750000000000000000)


def execution(a, b, keys, tx, legacy):
    cases = [
        (3, dict(chan=b"channel-55")),
        (6, dict(denom=b"ibc/" + b"AA" * 32)),
        (13, dict(timeout=0)),
        (40, dict(timeout=1)),
        (5, dict(amount=b"2000000")),
        (0, dict(denom=b"atom", amount=str(MAX).encode())),
        (0, dict(denom=b"atom", amount=str(MAX).encode())),
        (5, dict(amount=str(MAX - 1).encode())),
        (0, dict(amount=str(MAX).encode())),
    ]
    return (
        [[tx(0, i, send(a, **kw))] for i, (_, kw) in enumerate(cases)],
        [code for code, _ in cases],
        lambda h: [],
    )


def blocked(net, reason, code):
    def settings(g, a, b):
        configure(g, a, b)
        if reason == "transfer":
            g["transfer"]["params"]["send_enabled"] = False
        elif reason == "bank":
            g["bank"]["send_enabled"] = [dict(denom="utia", enabled=False)]
        elif reason == "capability":
            g["capability"]["owners"].pop(0)
        elif reason == "frozen":
            g["ibc"]["client_genesis"]["clients"][0]["client_state"]["is_frozen"] = True
        elif reason == "closed":
            g["ibc"]["channel_genesis"]["channels"][0]["state"] = "STATE_CLOSED"

    def attempt(a, b, keys, tx, legacy):
        return [[tx(0, 0, send(a))]], [code], lambda h: []

    compare(net, attempt, settings)


REASONS = [
    ("transfer", 7),
    ("bank", 7),
    ("capability", 9),
    ("frozen", 29),
    ("closed", 5),
]

if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
        compare(net, execution, configure)
        for reason, code in REASONS:
            blocked(net, reason, code)
