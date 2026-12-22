"""Full-width ICS20 escrow, returning vouchers and forwarding refunds."""

from hashlib import sha256

from protocol import msg
from signed_forwarding import run as forward
from signed_scenario import compare
from signed_transfer_errors import MAX, configure, send

N = 2**204 + 11
VOUCHER = "ibc/" + sha256(b"transfer/channel-0/utia").hexdigest().upper()


def setup(g, a, b):
    configure(g, a, b)
    g["transfer"]["denom_traces"] = [
        {"path": "transfer/channel-0", "base_denom": "utia"}
    ]
    for row in (g["bank"]["balances"][-2]["coins"], g["bank"]["supply"]):
        row[0]["amount"] = str(3 * N)
        row.insert(1, {"denom": VOUCHER, "amount": str(3 * N)})


def transfers(a, b, keys, tx, legacy):
    cases = []
    probes = []
    for denom in (b"atom", VOUCHER.encode()):
        for n in [4 * N, N, MAX]:
            cases.append([tx(0, len(cases), send(a, denom, str(n).encode()))])
        for path, data in [
            (b"/cosmos.bank.v1beta1.Query/SupplyOf", msg(1, denom)),
            (b"/cosmos.bank.v1beta1.Query/Balance", msg(1, a) + msg(2, denom)),
            (b"/ibc.applications.transfer.v1.Query/TotalEscrowForDenom", msg(1, denom)),
        ]:
            probes.append(msg(6, msg(1, data) + msg(2, path)))
    return cases, [5, 0, 0] * 2, lambda h: probes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, transfers, setup)
        for timeout in (False, True):
            for local in (False, True):
                forward(net, timeout, local, amount=N)
