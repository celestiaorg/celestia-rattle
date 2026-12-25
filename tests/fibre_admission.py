"""Compare stateful escrow checks and signer power during Fibre admission."""

from proposal_fibre import fixture
from protocol import fields, frame, msg, oracle
from signed_check import execute


def run(kind):
    def configure(app, now):
        if kind == "foreign":
            supply = app["bank"]["supply"][0]
            supply["amount"] = str(int(supply["amount"]) - 100000000)
            balance = app["fibre"]["escrow_accounts"][0]["balance"]
            balance["denom"] = "atom"
            app["bank"]["supply"].insert(0, balance)
        if kind == "missing":
            app["fibre"]["escrow_accounts"] = []
            app["bank"]["balances"].pop()
            supply = app["bank"]["supply"][0]
            supply["amount"] = str(int(supply["amount"]) - 100000000)

    req, block, original, make = fixture(configure)
    checks = [
        make(0, signatures=s) for s in [[b""], [bytes(64)], [b""] * 20, [b""] * 500]
    ]
    checks.extend([make(0, promise_signature=s) for s in (bytes(64), bytes(32))])
    checks.extend(make(0, limit, signatures=[b""]) for limit in (49000, 51000, 60000))
    checks.append(make(0))
    stream = req + [msg(8, msg(1, tx)) for tx in checks]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, stream)))]
    got = execute(stream)
    for i in range(-len(checks), 0):
        assert expected[i] == got[i], (i, expected[i], got[i])
    assert expected == got
    codes = [dict(fields(r)).get(1, 0) for _, r in got[-len(checks) :]]
    assert (
        codes
        == {
            "missing": [1, 1, 1, 11, 1, 1, 11, 1, 1, 1],
            "foreign": [
                111222,
                111222,
                111222,
                11,
                111222,
                111222,
                11,
                111222,
                111222,
                111222,
            ],
            "funded": [18, 18, 18, 11, 18, 18, 11, 18, 18, 0],
        }[kind]
    )
    print(kind, codes)
    if kind == "funded":
        # Drive FinalizeBlock independently to verify the SDK execution mode.
        # ProcessProposal rejects this certificate before a live block commits.
        delivery = req + [
            msg(20, block.replace(msg(1, original), msg(1, checks[0]))),
            msg(11),
        ]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, delivery)))
        ]
        assert execute(delivery) == expected


if __name__ == "__main__":
    for kind in ("foreign", "funded", "missing"):
        run(kind)
