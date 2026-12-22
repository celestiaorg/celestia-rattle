"""CheckTx structural rejection order, before fee or sequence reservation."""

from protocol import msg, num, fields
from signed_scenario import compare
from signed_spend import any_msg
from signed_gas import blobs
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    bank = send(a, b, 1)
    blob = blobs(a, 478)
    requests = []

    def add(*items):
        signed = tx(0, 0, *items)
        for mode in [0, 1]:
            requests.append(msg(8, msg(1, signed) + num(2, mode)))

    add(blob, bank)
    add(bank, blob)
    add(blob, blob)
    add(*([bank] * 604))
    add(*([bank] * 605 + [blob]))
    if not legacy:

        def pay(fields_):
            p = b"".join(
                (num if isinstance(value, int) else msg)(k, value)
                for k, value in enumerate(fields_, 1)
            )
            return any_msg(b"/celestia.fibre.v1.MsgPayForFibre", msg(1, a) + msg(2, p))

        base = [
            b"rs-devnet-1",
            1,
            bytes(27) + b"\x01\x02",
            10,
            0,
            bytes(32),
            num(1, 1791955700),
            msg(1, bytes(33)),
            bytes(64),
        ]
        add(bank, pay(base))
        add(pay([]), bank)
        add(pay([]))
        for i, bad in [
            (0, b""),
            (1, 0),
            (1, 2**64 - 1),
            (2, b""),
            (2, bytes(10)),
            (2, bytes(29)),
            (2, bytes(28) + b"\xff"),
            (2, b"\x01" + bytes(28)),
            (2, b"\x00\x01" + bytes(27)),
            (2, b"\xff" * 29),
            (2, b"\xff" * 28 + b"\xfe"),
            (2, b"\xff" * 28 + b"\x00"),
            (2, b"\xff" + bytes(28)),
            (3, 0),
            (4, 1),
            (5, bytes(20)),
            (6, num(1, 2**64 - 62135596800)),
            (7, b""),
            (8, b""),
        ]:
            damaged = base.copy()
            damaged[i] = bad
            add(pay(damaged))
    add(bank)
    return [[], [tx(0, 0, bank)]], [0], lambda h: requests if h == 1 else []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        rec = compare(net, scenario)
        results = [
            dict(fields(next(fields(r))[1]))
            for q, r, _ in rec
            if next(fields(q))[0] == 8
        ]
        assert all(v.get(1) for v in results[:-2])
        assert not results[-2].get(1)
        print(net, len(results), "CheckTx replies matched")
