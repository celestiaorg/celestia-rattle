"""Pay fees that exceed machine integers and cross the legacy priority overflow."""

from protocol import fields, msg
from signed_scenario import compare
from signed_check import sign, send
from signed_redelegation import history
from simulate_devnets import queries


def run(net):
    chain = dict(fields(next(fields(history(net)[0]))[1]))[2]
    extra = 2**252

    def configure(g, a, b):
        g["bank"]["balances"][-2]["coins"][-1]["amount"] = str(extra + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + extra)

    def scenario(a, b, keys, tx, legacy):
        seq = 0
        cases = [[]]
        codes = []
        probes = {}
        for amount in (
            2**150,
            (2**256 - 1) // 1000000,
            (2**256 - 1) // 1000000 + 1,
            2**250,
            2**253,
        ):
            raw = sign(
                keys[0],
                a,
                seq=seq,
                account=2,
                chain=chain,
                messages=[send(a, b, 1)],
                gas=300000,
                fee_amount=amount,
            )
            probes[len(cases)] = list(queries(raw)) + [msg(8, msg(1, raw))]
            cases.append([raw])
            code = (
                111222
                if legacy and amount * 1000000 >= 2**256
                else 5
                if amount > extra
                else 0
            )
            seq += int(code == 0)
            codes.append(code)
        return cases + [[]], codes, lambda h: probes.get(h, [])

    # celestia-rs differs from Go in a fee above int64: Go panics.
    compare(net, scenario, configure, recorded="wide-fees", logs=False)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
