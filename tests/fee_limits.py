"""Fees and gas limits near the bounds of the integers of Go."""

from fresh_signers import run, spend

if __name__ == "__main__":
    fees = 2**63 - 1, 2**63, 2**64, 2**65, 2**128, 2**235, 2**237, 2**256 - 1
    cases = [dict(fee_amount=n) for n in fees]
    for coins in (
        [(b"utia", 20000), (b"atom", 2**70)],
        [(b"atom", 2**250), (b"utia", 20000)],
        [(b"atom", 20000)],
        [(b"utia", 20000), (b"utia", 1)],
        [(b"utia", 0)],
        [],
    ):
        cases.append(dict(fee_coins=coins))
    cases += [dict(gas=n) for n in (0, 1, 2**63 - 1, 2**63, 2**64 - 1)]
    for gas, fee in (1, 2**63), (2**63, 2**63), (2**62, 2**200), (1, 2**256 - 1):
        cases.append(dict(gas=gas, fee_amount=fee))
    # Go adds the messages of the transaction to the text of a panic.
    run("fee-limits", [[(spend, c) for c in cases]], logs="state")
