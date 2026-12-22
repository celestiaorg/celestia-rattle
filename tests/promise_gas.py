"""Exercise each metered operation of a validator-certified Fibre payment."""

from import_grants import when
from proposal_fibre import fixture
from protocol import fields, frame, msg, oracle
from signed_check import execute


def scenario(kind):
    def configure(app, now):
        f = app["fibre"]
        escrow = f["escrow_accounts"][0]
        supply = app["bank"]["supply"][0]
        old = int(supply["amount"]) - 100000000
        total = {"small": 1, "wide": 2**150}.get(kind, 100000000)
        supply["amount"] = str(old + total)
        escrow["balance"]["amount"] = str(total)
        if kind == "missing":
            app["bank"]["balances"].pop()
            supply["amount"] = str(old)
            f["escrow_accounts"] = []
        if kind == "foreign":
            supply["amount"] = str(old)
            escrow["balance"]["denom"] = "atom"
            app["bank"]["supply"].insert(0, escrow["balance"])
        if kind == "wide":
            escrow["available_balance"] = {"denom": "utia", "amount": "0"}
            f["withdrawals"] = [
                {
                    "signer": escrow["signer"],
                    "amount": {"denom": "utia", "amount": str(n)},
                    "requested_timestamp": when(now - 100 + i),
                    "available_timestamp": when(now + 100 + i),
                }
                for i, n in enumerate([1, total - 1])
            ]

    req, block, original, make = fixture(configure)
    gas = 66000
    for step in range(100):
        tx = make(0, gas, kind == "early")
        txs = msg(1, tx)
        if kind == "duplicate":
            txs = msg(1, make(0)) + msg(1, make(1, gas))
        requests = req + [msg(20, block.replace(msg(1, original), txs)), msg(11)]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)

        def result(rows):
            return dict(fields([v for k, v in fields(rows[-2][1]) if k == 2][-1]))

        r = result(expected)
        a = result(actual)
        assert actual == expected, (kind, gas, r.get(3), r.get(6), a.get(3), a.get(6))
        if r.get(1) != 11:
            print(kind, step + 1, r.get(1, 0), r.get(3))
            assert r.get(1, 0) == (
                0 if kind in ("normal", "wide") else 111222 if kind == "foreign" else 18
            )
            return
        assert gas < r[6]
        gas = r[6]
    raise AssertionError(kind)


if __name__ == "__main__":
    for kind in ["normal", "wide", "early", "missing", "small", "duplicate", "foreign"]:
        scenario(kind)
