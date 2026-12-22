"""Check genesis escrow payout, withdrawal queues, payment pruning and replay floors."""

from base64 import b64encode
from hashlib import sha256
from import_grants import when
from protocol import msg, fields
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin

START = 1791955755
FIBRE = b"/celestia.fibre.v1."
HASHES = [sha256(bytes([i])).digest() for i in range(3)]


def configure(g, a, b):
    def amount(n):
        return dict(denom="utia", amount=str(n))

    holder = bech32(sha256(b"fibre").digest()[:20])
    bank = g["bank"]
    bank["balances"].append(dict(address=holder.decode(), coins=[amount(300000)]))
    bank["supply"][1]["amount"] = str(int(bank["supply"][1]["amount"]) + 300000)
    f = g["fibre"]
    f["escrow_accounts"] = [
        dict(
            signer=a.decode(), balance=amount(300000), available_balance=amount(150000)
        )
    ]
    f["withdrawals"] = [
        dict(
            signer=a.decode(),
            amount=amount(n),
            requested_timestamp=when(START + offset - 86400),
            available_timestamp=when(START + offset),
        )
        for offset, n in [(-1, 25000), (3, 50000), (99, 75000)]
    ]
    f["processed_payments"] = [
        dict(
            payment_promise_hash=b64encode(k).decode(),
            processed_at=when(START - 87000 + offset),
        )
        for k, offset in zip(HASHES, [-1, 5, 100])
    ]
    f["promise_freshness_floor"] = when(START - 86400 + 5)


def scenario(a, b, keys, tx, legacy):
    def queries(h):
        methods = [(b"EscrowAccount", a), (b"Withdrawals", a)] + [
            (b"IsPaymentProcessed", k) for k in HASHES
        ]
        return [
            msg(6, msg(1, msg(1, v)) + msg(2, FIBRE + b"Query/" + m))
            for m, v in methods
        ]

    withdraw = any_msg(FIBRE + b"MsgRequestWithdrawal", msg(1, a) + msg(2, coin(10000)))
    return [[], [], [tx(0, 0, withdraw)], []], [0], queries


if __name__ == "__main__":
    records = compare("empty", scenario, configure)
    replies = [
        dict(fields(next(fields(r))[1])).get(7, b"")
        for q, r, _ in records
        if next(fields(q))[0] == 6
    ]
    assert [bool(r) for r in replies[2:5]] == [False, True, True]
    assert [bool(r) for r in replies[7:10]] == [False, False, True]
    assert b"275000" in replies[0] and b"225000" in replies[5]
