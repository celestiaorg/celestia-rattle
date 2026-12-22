"""Signed blob payment declarations without attached data during InitChain."""

from base64 import b64encode

from genesis_transfers import run
from protocol import msg, uint
from signed_spend import any_msg


def cases(sender, recipient, create):
    def pay(size=20, version=0, namespace=300, width=32):
        url = "/celestia.blob.v1.MsgPayForBlobs"
        ns = namespace.to_bytes(29, "big")
        commitment = bytes(width)
        body = (
            msg(1, sender)
            + msg(2, ns)
            + msg(3, uint(size))
            + msg(4, commitment)
            + msg(8, uint(version))
        )
        return {
            "@type": url,
            "signer": sender.decode(),
            "namespaces": [b64encode(ns).decode()],
            "blob_sizes": [size],
            "share_commitments": [b64encode(commitment).decode()],
            "share_versions": [version],
        }, any_msg(url.encode(), body)

    return [
        ("pay", [[create, pay()]], True),
        ("before", [[pay()], [create]], True),
        ("twice", [[create, pay(), pay()]], True),
        ("large", [[create, pay(2000000)]], True),
        ("zero", [[create, pay(0)]], True),
        ("v1", [[create, pay(version=1)]], True),
        ("v2", [[create, pay(version=2)]], False),
        ("reserved", [[create, pay(namespace=0)]], False),
        ("short", [[create, pay(width=31)]], False),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)
