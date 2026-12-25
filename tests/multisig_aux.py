"""Auxiliary signatures on threshold accounts with an independent fee payer."""

from hashlib import sha256

from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, msg, num
from signed_check import bech32, send
from signed_multisig import key_bytes, mode, signature
from signed_redelegation import history
from signed_scenario import compare


def run(net, nested):
    chain = dict(fields(next(fields(history(net)[0]))[1]))[2]
    leaves = [ec.generate_private_key(ec.SECP256K1()) for _ in range(4)]
    tree = (2, [(2, leaves[:2]), *leaves[2:]]) if nested else (2, leaves[:3])
    public, amino = key_bytes(tree)
    sender = bech32(sha256(amino).digest()[:20])
    selected = {0: {0: 3, 1: 1}, 2: 3} if nested else {0: 3, 2: 1}

    def configure(g, a, b):
        g["auth"]["accounts"][-2]["address"] = sender.decode()
        g["bank"]["balances"][-2]["address"] = sender.decode()

    def scenario(a, b, keys, tx, legacy):
        payer = keys[1]

        def make(seq, self_paid=False, wrong_sequence=False, leaf=3, short=False):
            choices = {**selected, 0: {0: leaf, 1: 1} if nested else leaf}
            if short:
                if nested:
                    choices[0] = {0: leaf}
                else:
                    del choices[2]
            body = msg(1, send(sender, b, 25))
            seq_field = num(3, seq) if seq else b""
            owner = msg(1, public) + msg(2, mode(tree, choices)) + seq_field
            other = msg(1, key_bytes(payer)[0]) + msg(2, mode(payer, 1)) + seq_field
            fee = msg(1, msg(1, b"utia") + msg(2, b"10000")) + num(2, 400000)
            auth = msg(1, owner)
            if not self_paid:
                auth += msg(1, other)
                fee += msg(3, b)
            raw = msg(1, body) + msg(2, auth + msg(2, fee))
            direct = raw + msg(3, chain)
            aux = msg(1, body) + msg(2, public) + msg(3, chain) + num(4, 2)
            n = seq + int(wrong_sequence)
            if n:
                aux += num(5, n)
            out = raw + msg(
                3, signature(tree, choices, {1: direct + num(4, 2), 3: aux, leaf: aux})
            )
            if not self_paid:
                out += msg(3, signature(payer, 1, {1: direct + num(4, 3)}))
            return out

        cases = [
            *[make(0, leaf=mode_id) for mode_id in (0, 2, 191, 73)],
            make(0, short=True),
            make(0, self_paid=True),
            make(0, wrong_sequence=True),
            make(0),
            make(1),
        ]

        def checks(h):
            return [msg(8, msg(1, item)) for item in cases] if h == 1 else []

        return (
            [[], cases[:4], cases[4:-1], cases[-1:]],
            [4] * (len(cases) - 2) + [0, 0],
            checks,
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for nested in (False, True):
            run(net, nested)
