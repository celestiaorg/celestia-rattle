"""Exercise ABCI before InitChain and check that the first commit is unchanged."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, frame, msg, num, oracle
from signed_check import address, execute, sign
from signed_gas import blobs
from signed_redelegation import history
from test_payment import sample


def requests():
    key = ec.generate_private_key(ec.SECP256K1())
    sender = address(key)

    def payment(**kw):
        return sign(key, sender, account=0, seq=0, **kw)

    tx = payment()
    items = [
        b"",
        b"a",
        b"\x80",
        msg(1),
        msg(1) + msg(2),
        msg(1, b"abc"),
        tx,
        payment(memo=b"memo"),
        payment(fee_amount=0),
        payment(fee_amount=100000),
        payment(messages=[blobs(sender, 1)]),
        sample(),
        sample(declared=42),
    ]
    yield msg(3)
    for mode in (0, 1, 2, 2**32 - 1):
        for raw in items:
            yield msg(8, msg(1, raw) + num(2, mode))
    yield msg(21, msg(1, bytes(20)))
    root = bytes.fromhex(
        "3d96b7d238e7e0456f6af8e7cdf0a67bd6cf9c2089ecb559c659dcaa1f880353"
    )
    for h in (0, 1, 2, 2**64 - 1):
        for candidates in ([], [b""], [b"abc", tx, b"", tx]):
            for tag in (16, 17):
                body = b"".join(
                    msg(2 if tag == 16 else 1, t) for t in candidates
                ) + num(5, h)
                if tag == 17:
                    body += num(9, 1) + msg(10, root)
                yield msg(tag, body)
    yield msg(20, num(5, 1))
    yield msg(11)
    yield msg(3)


def run(net):
    ready = history(net)[:3] + [msg(3)]
    items = list(requests()) + ready

    def reference(qs):
        return [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, qs)))]

    expected = reference(items)
    assert expected[-4:] == reference(ready)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "node.wal"
        got = execute(items, path)
        for i, (a, b) in enumerate(zip(expected, got, strict=True)):
            assert a == b, (net, i, a[1][:175], b[1][:175])
        assert execute([msg(3)], path) == expected[-1:]
    print(net, len(items), "startup replies matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
