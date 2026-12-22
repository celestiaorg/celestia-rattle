"""Only v9 charges the last transaction for the square limit during processing."""

from proposal_limits import process
from protocol import msg, num
from signed_scenario import compare
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def pay(g, seq=0):
        return tx(0, seq, send(a, b, 1), gas=g)

    header = num(5, 2)
    probes = []
    # First signature costs 61,239 gas. The v9 params read costs another 1,033.
    for g in (61238, 61239, 61240, 62271, 62272, 62273):
        raw = pay(g)
        probes.append(msg(16, num(1, 10000000) + msg(2, raw) + header))
        probes.append(process([raw], header))
        probes.append(process([raw, pay(100000, 1)], header))
    return [[], [pay(100000)]], [0], lambda h: probes if h == 1 else []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
