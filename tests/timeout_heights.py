"""Check transactions that end near the current height, compared with Go.

The mempool checks run at the last height. From app version 11 they refuse a
transaction that ends there, because no later block can include it.
"""

from protocol import fields, msg, num
from signed_check import sign
from signed_redelegation import history
from signed_scenario import compare
from test_bank import send


def run(net, version):
    chain = dict(fields(next(fields(history(net)[0]))[1]))[2]

    def scenario(a, b, keys, tx, legacy):
        checks = []
        for limit in range(5):
            raw = sign(
                keys[0],
                a,
                seq=0,
                account=2,
                chain=chain,
                timeout=limit,
                messages=[send(a, b, 1)],
                gas=300000,
                fee_amount=10000,
            )
            # A new check, a repeated check and a simulation.
            checks.extend(msg(8, msg(1, raw) + num(2, mode)) for mode in (0, 1))
            checks.append(msg(6, msg(1, raw) + msg(2, b"/app/simulate")))
        return [[], [], []], [], lambda h: checks

    compare(net, scenario, recorded="timeout-heights", version=version)


if __name__ == "__main__":
    for v in (9, 10, 11):
        run("v9-empty" if v == 9 else "empty", v)
