"""Compare stateful escrow checks and signer power during Fibre admission."""

from proposal_fibre import fixture
from protocol import fields, frame, msg, oracle
from signed_check import execute


def run(kind):
    def configure(app, now):
        if kind == "funded":
            return
        supply = app["bank"]["supply"][0]
        supply["amount"] = str(int(supply["amount"]) - 100000000)
        if kind == "foreign":
            balance = app["fibre"]["escrow_accounts"][0]["balance"]
            balance["denom"] = "atom"
            app["bank"]["supply"].insert(0, balance)
        else:
            app["fibre"]["escrow_accounts"] = []
            app["bank"]["balances"].pop()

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
    error = {"funded": 18, "missing": 1, "foreign": 111222}[kind]
    last = 0 if kind == "funded" else error
    assert codes == [error] * 3 + [11, error, error, 11, error, error, last]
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


def signing_domain(length, missing=False):
    def configure(app, now):
        if missing:
            app["fibre"]["escrow_accounts"] = []
            app["bank"]["balances"].pop()
            supply = app["bank"]["supply"][0]
            supply["amount"] = str(int(supply["amount"]) - 100000000)

    req, _, _, make = fixture(configure, chain=b"x" * length)
    stream = req + [msg(8, msg(1, make(0)))]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, stream)))]
    actual = execute(stream)
    assert actual == expected
    result = dict(fields(actual[-1][1]))
    # The original promise signature belongs to another chain.
    reason = (
        b"escrow account not found"
        if missing
        else b"exceeds maximum 20"
        if length > 20
        else b"signature verification failed"
    )
    assert result[1] == (1 if missing else 18) and reason in result[3], result
    print(length, result[3])


if __name__ == "__main__":
    signing_domain(20)
    signing_domain(21)
    signing_domain(21, True)
    for kind in ("foreign", "funded", "missing"):
        run(kind)
