"""Compare delegation hooks and bank debits at individual SDK gas limits."""

from gas_steps import isolated
from protocol import msg
from signed_spend import any_msg
from signed_rewards import operator


def delegate(a, op, n, denom=b"utia"):
    coin = msg(1, denom) + msg(2, str(n).encode())
    return any_msg(
        b"/cosmos.staking.v1beta1.MsgDelegate", msg(1, a) + msg(2, op) + msg(3, coin)
    )


def run(net):
    op = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def wide(g, a, b):
        configure(g, a, b)
        extra = 2**150
        g["bank"]["balances"][-2]["coins"][-1]["amount"] = str(extra + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + extra)

    a, b, check = isolated(net, wide)
    assert check("wide balance", [delegate(a, op, 990001)]).get(1, 0) == 0
    a, b, check = isolated(net, configure)
    first = delegate(a, op, 543)
    for val, amount, denom, code in [
        (b"abc", 1, b"utia", 7),
        (a, 1, b"utia", 7),
        (operator(b), 1, b"utia", 3),
        (op, 0, b"utia", 18),
        (op, -1, b"utia", 18),
        (op, 1, b"atom", 18),
        (op, 990001, b"utia", 5),
        (op.upper(), 1, b"utia", 0),
    ]:
        r = check((val, amount, denom), [delegate(a, val, amount, denom)])
        assert r.get(1, 0) == code, r.get(3)
    for title, items, code in [
        ("first", [first], 0),
        ("repeat", [first, delegate(a, op, 989457)], 0),
        ("overdraw", [delegate(a, op, 990001)], 5),
    ]:
        limit = 60000
        for i in range(220):
            r = check(title, items, limit)
            if r.get(1) != 11:
                assert r.get(1, 0) == code, r.get(3)
                print(net, title, i + 1, "boundaries", r[6])
                break
            assert limit < r[6] < 300000
            limit = r[6]
        else:
            raise AssertionError("no completion")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
