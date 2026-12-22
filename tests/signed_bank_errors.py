"""Exercise bank and vesting validation order, Keeper gas, and rollback."""

from hashlib import sha256
from gas_steps import isolated
from signed_check import send, bech32
from signed_spend import any_msg
from protocol import msg, num


def coin(n, d=b"utia"):
    return msg(1, d) + msg(2, n)


def run(net):
    a, b, check = isolated(net)
    blocked = bech32(sha256(b"mint").digest()[:20])
    dest = bech32(bytes([88]) * 20)

    def pay(*coins):
        return any_msg(
            b"/cosmos.bank.v1beta1.MsgSend",
            msg(1, a) + msg(2, b) + b"".join(msg(3, c) for c in coins),
        )

    def multi(*outputs):
        def row(dest, n):
            return msg(1, dest) + msg(2, coin(n))

        return any_msg(
            b"/cosmos.bank.v1beta1.MsgMultiSend",
            msg(1, row(a, b"1"))
            + b"".join(msg(2, row(addr, n)) for addr, n in outputs),
        )

    def vest(addr, n=b"17", start=1791955555, end=1792955755, delayed=0):
        return any_msg(
            b"/cosmos.vesting.v1beta1.MsgCreateVestingAccount",
            msg(1, a)
            + msg(2, addr)
            + msg(3, coin(n))
            + num(4, end)
            + num(5, delayed)
            + num(6, start),
        )

    tests = [
        (4, send(a, blocked, 1)),
        (0, send(a, b.upper(), 1)),
        (10, pay()),
        (10, pay(coin(b"0"))),
        (10, pay(coin(b"-3"))),
        (10, pay(coin(b"4", b"ut"))),
        (10, pay(coin(b"1"), coin(b"1"))),
        (10, pay(coin(b"1"), coin(b"1", b"atom"))),
        (0, pay(coin(b"0001"))),
        (0, pay(coin(b"0x10"))),
        (2, pay(coin(b"1x"))),
        (111222, pay(coin(b""))),
        (4, multi((blocked, b"1"))),
        (4, multi((b, b"2"))),
        (10, multi((b, b"0"))),
        (3, multi()),
        (18, vest(b)),
        (4, vest(blocked)),
        (18, vest(dest, start=0)),
        (18, vest(dest, end=0)),
        (18, vest(dest, end=1)),
        (0, vest(dest, delayed=1)),
        (0, vest(dest, b"0007")),
        (5, vest(dest, b"990001")),
        (10, vest(dest, b"0", start=0)),
        (4, send(a, b, 100), send(a, blocked, 1)),
        (18, vest(dest), vest(dest)),
        (5, vest(dest), send(a, b, 990000)),
    ]
    for addr in (b"", b"bad", b"celestia1x", b[:-1] + b"#"):
        tests.extend([(7, send(a, addr, 1)), (7, multi((addr, b"1"))), (7, vest(addr))])
    for i, (code, *items) in enumerate(tests):
        result = check(i, items)
        assert result.get(1, 0) == code, (i, code, result.get(1), result.get(3))
    print(net, len(tests), "bank and vesting results and commitments matched")
    limit = 60000
    steps = 0
    while True:
        r = check("vesting", [vest(dest)], limit)
        steps += 1
        if not r.get(1):
            break
        assert r[1] == 11 and limit < r[6] < 300000, (r[1], r.get(3))
        limit = r[6]
    print(net, steps, "vesting gas boundaries passed")

    def disable(genesis, a, b):
        genesis["bank"]["send_enabled"] = [{"denom": "utia", "enabled": False}]

    a, b, check = isolated(net, disable)
    for addr in (b, blocked, dest):
        result = check("vesting disabled", [vest(addr)])
        assert result[1] == 5 and result[8] == b"bank"
    print(net, "disabled send precedes blocked recipient and account lookup")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
