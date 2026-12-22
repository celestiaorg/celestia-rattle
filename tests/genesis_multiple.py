"""Deliver gentxs with distinct signers and an optional separate fee payer."""

import base64
import json
from copy import deepcopy
from cryptography.hazmat.primitives.asymmetric import ec
from genesis_signatures import fixture
from signed_check import address, execute, public
from signed_multiple import transaction
from protocol import msg, fields, frame, oracle


def two_accounts(net):
    body, raw, original, key, sender, first, commit = fixture(net)
    keys = [key, ec.generate_private_key(ec.SECP256K1())]
    accounts = [sender, address(keys[1])]
    other = original["auth"]["accounts"][1]
    for row in original["bank"]["balances"]:
        if row["address"] == other["address"]:
            row["address"] = accounts[1].decode()
    other.update(address=accounts[1].decode(), sequence="2")
    return body, raw, original, keys, accounts, first, commit


def run(net):
    body, raw, original, keys, accounts, first, commit = two_accounts(net)
    for case, senders, payer, aux in [
        ("both", [0, 1], None, ()),
        ("reverse", [1, 0], None, ()),
        ("repeat", [0, 1, 0], 1, ()),
        ("payer", [0], 1, ()),
        ("aux", [1], 0, (1,)),
        ("bad aux", [1], 0, (0,)),
        ("swap", [0, 1], None, ()),
        ("corrupt", [0, 1], None, ()),
        ("seq", [0, 1], None, ()),
    ]:
        app = deepcopy(original)
        tx = app["genutil"]["gen_txs"][0]
        messages = []
        for i in senders:
            messages.append(
                {
                    "@type": "/cosmos.bank.v1beta1.MsgSend",
                    "from_address": accounts[i].decode(),
                    "to_address": accounts[1 - i].decode(),
                    "amount": [{"denom": "utia", "amount": str(9 + i)}],
                }
            )
        tx["body"].update(messages=messages, memo="", timeout_height="0")
        info = tx["auth_info"]
        sequences = [1, 3 if case == "seq" else 2]
        order = list(dict.fromkeys(senders + ([] if payer is None else [payer])))
        signers = []
        for i in order:
            signer = deepcopy(info["signer_infos"][0])
            signer["public_key"]["key"] = base64.b64encode(public(keys[i])).decode()
            signer["sequence"] = str(sequences[i])
            if i in aux:
                signer["mode_info"]["single"]["mode"] = "SIGN_MODE_DIRECT_AUX"
            signers.append(signer)
        info["signer_infos"] = signers
        if payer is not None:
            info["fee"]["payer"] = accounts[payer].decode()
        wire = transaction(
            keys,
            accounts,
            senders,
            payer,
            sequences,
            gas=200000,
            aux=aux,
            chain=dict(fields(body))[2],
            fee_amount=500000,
            genesis_mode=True,
        )
        signatures = [v for tag, v in fields(wire) if tag == 3]
        if case == "swap":
            signatures.reverse()
        if case == "corrupt":
            signatures[-1] = bytes(64)
        tx["signatures"] = [base64.b64encode(s).decode() for s in signatures]
        req = msg(5, body.replace(msg(5, raw), msg(5, json.dumps(app).encode())))
        valid = case in ("both", "reverse", "repeat", "payer", "aux")
        requests = [req, first, commit, msg(3)] if valid else [req]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)
        for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, case, i, x[1][:230], y[1][:230])
        assert expected[0][0] == (6 if valid else 1), (net, case, expected[0][1][:200])
    print(net, "multi-account genesis authorization matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
