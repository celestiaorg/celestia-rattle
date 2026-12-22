"""Fibre promise validation for genesis transactions."""

from base64 import b64encode

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from genesis_transfers import run
from import_grants import when
from protocol import frame, msg, num
from signed_check import public
from signed_spend import any_msg, coin


def cases(sender, recipient, create, owner=None):
    def encode(raw):
        return b64encode(raw).decode()

    def pay(
        timeout=False,
        height=1,
        size=10,
        sigs=(bytes(64),),
        chain="rs-devnet-1",
        sig=bytes(64),
        offset=0,
    ):
        url = "/celestia.fibre.v1.Msg" + (
            "PaymentPromiseTimeout" if timeout else "PayForFibre"
        )
        ns = (300).to_bytes(29, "big")
        key = bytes(33)
        t = 1791955755 + offset
        if sig is None:
            private = owner or ec.generate_private_key(ec.SECP256K1())
            key = public(private)
            stamp = (
                b"\x01" + (t + 62135596800).to_bytes(8, "big") + bytes(4) + b"\xff\xff"
            )
            raw = (
                key
                + ns
                + size.to_bytes(4, "big")
                + bytes(36)
                + height.to_bytes(8, "big")
                + stamp
            )
            doc = b"COMET::RAW_BYTES::SIGN" + frame(
                msg(1, chain.encode()) + msg(2, raw) + msg(3, b"fibre/pp:v0")
            )
            r, s = utils.decode_dss_signature(
                private.sign(doc, ec.ECDSA(hashes.SHA256()))
            )
            sig = r.to_bytes(32, "big") + min(
                s, private.curve.group_order - s
            ).to_bytes(32, "big")
        promise = {
            "chain_id": chain,
            "height": str(height),
            "namespace": encode(ns),
            "blob_size": size,
            "commitment": encode(bytes(32)),
            "creation_timestamp": when(t),
            "signer_public_key": {"key": encode(key)},
            "signature": encode(sig),
        }
        p = (
            msg(1, chain.encode())
            + (num(2, height) if height else b"")
            + msg(3, ns)
            + (num(4, size) if size else b"")
            + msg(6, bytes(32))
            + msg(7, num(1, t))
            + msg(8, msg(1, key))
            + msg(9, sig)
        )
        item = {"@type": url, "signer": sender.decode(), "payment_promise": promise}
        body = msg(1, sender) + msg(2, p)
        if not timeout:
            item["validator_signatures"] = list(map(encode, sigs))
            body += b"".join(msg(3, s) for s in sigs)
        return item, any_msg(url.encode(), body)

    if owner:

        def deposit(n):
            url = "/celestia.fibre.v1.MsgDepositToEscrow"
            return {
                "@type": url,
                "signer": sender.decode(),
                "amount": {"denom": "utia", "amount": str(n)},
            }, any_msg(url.encode(), msg(1, sender) + msg(2, coin(n)))

        funds = deposit(1500000)
        payment = pay(sig=None)
        return [
            ("funded", [[create, funds, payment]], True),
            ("separate", [[create, funds], [payment]], True),
            ("exact", [[deposit(695000), payment, create]], True),
            ("insufficient", [[create, deposit(694999), payment]], False),
            ("replayed", [[create, funds, payment], [payment]], False),
            ("pending", [[create, funds, pay(True, sig=None)]], False),
            (
                "timeout payout",
                [[create, funds, pay(True, sig=None, offset=-3601)]],
                True,
            ),
        ]
    return [
        ("signed", [[create, pay(sig=None)]], False),
        ("signed timeout", [[create, pay(True, sig=None)]], False),
        ("foreign", [[create, pay(sig=None, chain="other")]], False),
        ("future", [[create, pay(sig=None, height=2)]], False),
        ("expired", [[create, pay(sig=None, offset=-3601)]], False),
        ("clock", [[create, pay(sig=None, offset=620)]], False),
        ("short promise", [[create, pay(sig=b"a")]], False),
        ("long chain", [[create, pay(chain="a" * 21)]], False),
        ("pay", [[create, pay()]], False),
        ("single", [[create], [pay()]], False),
        ("timeout", [[create, pay(True)]], False),
        ("height", [[create, pay(height=0)]], False),
        ("empty", [[create, pay(size=0)]], False),
        ("validators", [[create, pay(sigs=())]], False),
        ("short", [[create, pay(sigs=(b"a",))]], False),
        ("chain", [[create, pay(chain="other")]], False),
    ]


if __name__ == "__main__":
    run("empty", cases)
    owner = ec.generate_private_key(ec.SECP256K1())
    run("empty", lambda *args: cases(*args, owner=owner), signing_key=owner)
