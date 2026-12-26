"""Signer keys that do not match an account, or that use unusual encodings."""

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

from protocol import fields, msg, num
from signed_check import address, public, send
from signed_redelegation import history
from signed_scenario import compare


def signature(key, doc):
    der = key.sign(doc, ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
    r, s = utils.decode_dss_signature(der)
    s = min(s, key.curve.group_order - s)
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def sign_parts(key, number, body, auth, chain):
    """Sign encoded transaction parts in direct mode."""
    doc = msg(1, body) + msg(2, auth) + msg(3, chain) + num(4, number)
    return msg(1, body) + msg(2, auth) + msg(3, signature(key, doc))


def spend(key, signer, number, infos, chain):
    """Pay 5utia with the given list of encoded SignerInfo."""
    fee = msg(1, msg(1, b"utia") + msg(2, b"10000")) + num(2, 200000)
    auth = b"".join(msg(1, i) for i in infos) + msg(2, fee)
    return sign_parts(key, number, msg(1, send(signer, signer, 5)), auth, chain)


URL = b"/cosmos.crypto.secp256k1.PubKey"
DIRECT = msg(2, msg(1, num(1, 1)))


ED = b"/cosmos.crypto.ed25519.PubKey"
P256 = b"/cosmos.crypto.secp256r1.PubKey"
KEYS = [ec.derive_private_key(100 + i, ec.SECP256K1()) for i in range(12)]


def encodings(good, other):
    key = msg(2, msg(1, good))
    return [
        # Fields out of order, repeated or empty: Go keeps its own encoding.
        key + msg(1, URL),
        msg(1, b"/x") + msg(1, URL) + key,
        msg(1, URL) + msg(2, b"") + key,
        msg(1, URL) + msg(2, msg(1, other) + msg(1, good)),
        msg(1, URL) + msg(2, msg(1, other)),
        msg(1, ED) + msg(2, msg(1, bytes(32))),
        msg(1, ED) + msg(2, msg(1, good[1:])),
        msg(1, P256) + key,
        msg(1, b"/cosmos.bank.v1beta1.MsgSend") + msg(2, b""),
        msg(1, b"/x") + msg(2, b""),
        b"",
        msg(1, URL) + key,
    ]


def configure(g, a, b):
    for i, key in enumerate(KEYS, 4):
        entry = dict(g["auth"]["accounts"][-1], address=address(key).decode())
        g["auth"]["accounts"].append(entry | dict(account_number=str(i)))
        coins = [dict(denom="utia", amount="1000000")]
        g["bank"]["balances"].append(dict(address=address(key).decode(), coins=coins))
    supply = g["bank"]["supply"][-1]
    supply["amount"] = str(int(supply["amount"]) + 10**6 * len(KEYS))


def scenario(a, b, keys, tx, old):
    def block(seqs):
        out = []
        for i, key in enumerate(KEYS):
            for seq in seqs:
                info = encodings(public(key), public(keys[0]))[i]
                info = msg(1, info) + DIRECT + num(3, seq)
                out.append(spend(key, address(key), 4 + i, [info], CHAIN))
        return out

    # A key that the first block stored must match the later signatures.
    plain = [
        spend(
            k,
            address(k),
            4 + i,
            [msg(1, encodings(public(k), b"")[-1]) + DIRECT + num(3, 1)],
            CHAIN,
        )
        for i, k in enumerate(KEYS)
    ]
    return [block([0]), plain, block([1, 2])], [], lambda h: []


if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        CHAIN = dict(fields(next(fields(history(net)[0]))[1]))[2]
        compare(net, scenario, configure, recorded="signer-keys", version=version)
