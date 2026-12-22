"""Compare invalid client and consensus states before fees and execution."""

from protocol import msg, num
from import_clients import CLIENT
from signed_scenario import compare
from signed_spend import any_msg

TM = b"/ibc.lightclients.tendermint.v1."
SOLO = b"/ibc.lightclients.solomachine.v3."


def scenario(a, b, keys, tx, legacy):
    items = []
    codes = []

    def add(body, code, method=b"CreateClient"):
        raw = any_msg(b"/ibc.core.client.v1.Msg" + method, body + msg(3, a))
        items.append(tx(0, 0, raw))
        codes.append(code)

    def create(kind, state, code, cons=None, other=None):
        body = msg(1, any_msg(kind + b"ClientState", state))
        if cons is not None:
            body += msg(2, any_msg((other or kind) + b"ConsensusState", cons))
        add(body, code)

    add(b"", 14)
    for method in [b"UpdateClient", b"SubmitMisbehaviour"]:
        add(msg(1, b"07-tendermint-2"), 14, method)
        add(msg(2, any_msg(TM + b"ClientState", b"")), 2, method)
    chain = msg(1, b"test-2")
    trust = msg(2, num(1, 1) + num(2, 3))
    period = msg(3, num(1, 5))
    unbond = msg(4, num(1, 10))
    drift = msg(5, num(1, 2))
    height = msg(7, num(1, 2) + num(2, 1))
    head = chain + trust + period
    times = head + unbond + drift
    state = times + height + msg(8, b"")
    for invalid, code in [
        (b"", 2),
        (msg(1, b"a" * 51), 2),
        (chain, 1),
        (chain + msg(2, num(1, 1) + num(2, 4)), 1),
        (chain + trust, 3),
        (head, 4),
        (head + unbond, 7),
        (times, 5),
        (times + msg(7, num(1, 2)), 5),
        (head + msg(4, num(1, 5)) + drift + height, 3),
        (times + height, 13),
        (state + msg(9, b"upgrade") + msg(9, b" "), 3),
        (state, 14),
    ]:
        create(TM, invalid, code)
    root = msg(2, msg(1, b"root"))
    create(TM, state, 8, b"")
    create(TM, state, 1, root + msg(3, b"x"))
    create(TM, state, 8, root)
    create(TM, state, 10, b"", SOLO)
    seq = num(1, 1)
    create(SOLO, b"", 2)
    create(SOLO, seq, 2)
    key = msg(1, any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, b"x" * 32)))
    valid = key + num(3, 10)
    create(SOLO, msg(3, valid), 3)
    for cons in [b"", num(3, 1), msg(2, b" ") + num(3, 1)]:
        create(SOLO, seq + msg(3, cons), 8)
        create(SOLO, seq + msg(3, valid), 8, cons)
    create(SOLO, seq + msg(3, valid), 10, b"", TM)
    return [items[i : i + 5] for i in range(0, len(items), 5)], codes, lambda h: []


def execution(a, b, keys, tx, legacy, disabled=False):
    start = 1792048738 if legacy else 1791955755
    cases = []
    codes = []

    def add(kind, state, cons, code):
        body = (
            msg(1, any_msg(kind + b"ClientState", state))
            + msg(2, any_msg(kind + b"ConsensusState", cons))
            + msg(3, a)
        )
        cases.append(
            [tx(0, len(cases), any_msg(b"/ibc.core.client.v1.MsgCreateClient", body))]
        )
        codes.append(10 if disabled else code)

    key = msg(1, any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, b"x" * 32)))
    initial = key + num(3, 10)
    for freeze, cons, code in [
        (False, key + num(3, 11), 8),
        (True, initial, 29),
        (False, initial, 0),
    ]:
        add(
            SOLO,
            num(1, 1) + (num(2, 1) if freeze else b"") + msg(3, initial),
            cons,
            code,
        )
    base = (
        msg(1, b"test-2")
        + msg(2, num(1, 1) + num(2, 3))
        + msg(3, num(1, 1000))
        + msg(4, num(1, 2000))
        + msg(5, num(1, 2))
    )
    height = num(1, 2) + num(2, 1)
    for freeze, ts, code in [(False, 1, 29), (True, start, 29), (False, start, 0)]:
        state = base + msg(6, height if freeze else b"") + msg(7, height) + msg(8, b"")
        cons = msg(1, num(1, ts)) + msg(2, msg(1, b"root"))
        add(TM, state, cons, code)

    def queries(h):
        return [
            msg(6, msg(1, msg(1, ident)) + msg(2, CLIENT + method))
            for ident in (b"09-localhost", b"06-solomachine-0", b"07-tendermint-1")
            for method in (b"ClientState", b"ClientStatus")
        ]

    return cases, codes, queries


def wildcard(g, a, b):
    g["ibc"]["client_genesis"]["params"]["allowed_clients"] = ["*"]


def disabled(g, a, b):
    g["ibc"]["client_genesis"]["params"]["allowed_clients"] = ["09-localhost"]


if __name__ == "__main__":
    from functools import partial

    for net in ("empty", "v9-empty"):
        compare(net, scenario)
        compare(net, execution)
        compare(net, execution, wildcard)
        compare(net, partial(execution, disabled=True), disabled)
