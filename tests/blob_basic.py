"""Stripped payment declarations on the application boundary, without DA attachments."""

from protocol import msg, uint
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    ns = (300).to_bytes(29, "big")

    def pay(
        signer=a, namespaces=(ns,), sizes=(20,), versions=(0,), commitments=(bytes(32),)
    ):
        body = msg(1, signer)
        body += b"".join(msg(2, n) for n in namespaces)
        body += msg(3, b"".join(map(uint, sizes))) if sizes else b""
        body += b"".join(msg(4, c) for c in commitments)
        body += msg(8, b"".join(map(uint, versions))) if versions else b""
        return any_msg(b"/celestia.blob.v1.MsgPayForBlobs", body)

    invalid = [
        (11132, pay(namespaces=())),
        (11133, pay(versions=())),
        (11134, pay(sizes=())),
        (11135, pay(commitments=())),
        (11130, pay(sizes=(1, 2))),
        (11130, pay(versions=(1, 0))),
        (11136, pay(namespaces=(bytes(28),))),
        (11136, pay(namespaces=(b"\x01" + bytes(28),))),
        (11136, pay(namespaces=(b"\x00\x01" + bytes(27),))),
        (11110, pay(namespaces=(bytes(29),))),
        (11110, pay(namespaces=(b"\xff" * 29,))),
        (11137, pay(namespaces=(b"\xff" + bytes(28),))),
        (11123, pay(versions=(2,))),
        (1, pay(signer=b"bad")),
        (11116, pay(commitments=(bytes(31),))),
    ]
    malformed = [tx(0, 0, t) for _, t in invalid]
    bank = send(a, b, 10)
    good = [
        tx(0, 0, pay(sizes=(0,))),
        tx(0, 1, bank, pay()),
        tx(0, 2, pay(), pay(versions=(1,))),
        tx(0, 3, pay(), bank),
    ]

    def probe(h):
        if h != 1:
            return []
        return [
            q
            for t in malformed + [tx(0, 0, pay(sizes=(0,))), tx(0, 0, bank, pay())]
            for q in [msg(8, msg(1, t)), *queries(t)]
        ]

    return [[], malformed + good], [k for k, _ in invalid] + [0] * len(good), probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
