"""Compare CheckTx, simulation and FinalizeBlock for invalid Fibre messages."""

from protocol import fields, msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def item(name, body):
        return any_msg(b"/celestia.fibre.v1.Msg" + name, body)

    tests = []
    for url in [b"DepositToEscrow", b"RequestWithdrawal"]:
        for addr, denom, n in [
            (b"bad", b"utia", b"1"),
            (a, b"utia", None),
            (a, b"utia", b""),
            (a, b"utia", b"-3"),
            (a, b"utia", b"0"),
            (a, b"u", b"5"),
        ]:
            coin = msg(2, msg(1, denom) + msg(2, n)) if n is not None else b""
            tests.append(item(url, msg(1, addr) + coin))
    prefix = (
        msg(1, b"rs-devnet-1")
        + num(2, 1)
        + msg(3, bytes(27) + b"\x01\x02")
        + num(4, 10)
        + msg(6, bytes(32))
        + msg(7, num(1, 1791955700))
    )
    key = msg(8, msg(1, bytes(33)))
    signed = prefix + key + msg(9, bytes(64))
    for url in [b"PayForFibre", b"PaymentPromiseTimeout"]:
        for who, p in [(b"bad", signed), (a, b""), (a, prefix), (a, prefix + key)]:
            tests.append(item(url, msg(1, who) + msg(2, p)))
    for sigs in [b"", msg(3, b"bad"), msg(3, b"") * 1001]:
        tests.append(item(b"PayForFibre", msg(1, a) + msg(2, signed) + sigs))
    raw = [tx(0, 0, entry) for entry in tests]

    def probe(h):
        if h != 1:
            return []
        return [req for t in raw for req in [msg(8, msg(1, t)), *queries(t)]]

    return (
        [[], raw + [tx(0, 0, send(a, b, 2))]],
        [7, 10, 10, 10, 10, 10] * 2 + [7, 18, 8, 18] * 2 + [18] * 3 + [0],
        probe,
    )


if __name__ == "__main__":
    compare("empty", scenario)
