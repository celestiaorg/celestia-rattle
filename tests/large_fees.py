"""Go converts each sufficient fee to 64 bits for its metrics, or panics."""

from protocol import fields, msg
from signed_check import sign
from signed_redelegation import history
from signed_scenario import compare
from signed_spend import any_msg, coin
from upper_addresses import BANK, rich

FEES = [2**53 + 1, 2**63 - 1, 2**63, 2**64, 2**128, 2**236, 2**237, 2**255, 2**256 - 1]
GAS = [1, 1000, 200000, 2**63 - 1, 2**63, 2**64 - 1]


def scenario(a, b, keys, tx, legacy):
    send = any_msg(BANK + b"Send", msg(1, a) + msg(2, b) + msg(3, coin(5)))

    def pay(coins, gas=200000, seq=0):
        return sign(
            keys[0],
            a,
            seq=seq,
            account=2,
            chain=CHAIN,
            messages=[send],
            gas=gas,
            fee_coins=coins,
        )

    wide = [pay([(b"utia", n)]) for n in FEES]
    limits = [pay([(b"utia", n)], gas) for n in (FEES[2], FEES[-1]) for gas in GAS]
    mixed = [
        pay([(b"atom", m), (b"utia", n)])
        for m, n in (
            (5, 2**63),
            (2**237, 10000),
            (2**237, 2**237),
            (2**63, 10000),
            (5, 10000),
        )
    ]
    checks.extend(wide + limits + mixed)
    return (
        [wide, limits, mixed],
        None,
        lambda h: [msg(8, msg(1, t)) for t in checks[:14]],
    )


if __name__ == "__main__":
    for version in (9, 10, 11):
        checks = []
        net = "v9-empty" if version == 9 else "empty"
        CHAIN = dict(fields(next(fields(history(net)[0]))[1]))[2]
        compare(net, scenario, rich, recorded="large-fees", version=version)
