"""Verify signed validator genesis transactions against the SDK ante handler."""

import base64
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def edit(tx, case):
    body = tx["body"]
    info = tx["auth_info"]
    signer = info["signer_infos"][0]
    create = body["messages"][0]
    if case == "memo":
        body["memo"] += "x"
    elif case == "long":
        body["memo"] = "m" * 257
    elif case == "missing":
        tx["signatures"] = []
    elif case == "extra":
        tx["signatures"] *= 2
    elif case == "empty":
        tx["signatures"] = [""]
    elif case == "short":
        tx["signatures"] = ["YQ=="]
    elif case == "sequence":
        signer["sequence"] = "1"
    elif case == "no key":
        signer["public_key"] = None
    elif case == "no signer":
        info["signer_infos"] = []
    elif case.startswith("SIGN_MODE_"):
        signer["mode_info"]["single"]["mode"] = case
    elif case == "wrong key":
        signer["public_key"] = create["pubkey"]
    elif case == "no mode":
        signer["mode_info"] = None
    elif case == "no fee":
        info["fee"] = None
    elif case == "no messages":
        body["messages"] = []
    elif case == "timeout":
        body["timeout_height"] = "1"
    elif case == "fee":
        info["fee"]["gas_limit"] = "1"
    elif case == "name":
        create["description"]["moniker"] += "y"
    elif case == "rate":
        create["commission"]["rate"] = "0.15"
    elif case == "equivalent":
        # The protobuf sign bytes are unchanged by these JSON spellings.
        create["commission"]["rate"] = create["commission"]["rate"].rstrip("0")
        sig = base64.b64decode(tx["signatures"][0])
        tx["signatures"] = [base64.urlsafe_b64encode(sig).decode().rstrip("=")]
    else:
        raise ValueError(case)


def run(net):
    init, first, commit = history(net)[:3]
    body = next(fields(init))[1]
    raw = dict(fields(body))[5]
    chain = dict(fields(body))[2]
    original = json.loads(raw)
    cases = [
        "memo",
        "long",
        "missing",
        "extra",
        "empty",
        "short",
        "sequence",
        "no key",
        "no signer",
        "SIGN_MODE_UNSPECIFIED",
        "SIGN_MODE_TEXTUAL",
        "SIGN_MODE_DIRECT_AUX",
        "SIGN_MODE_LEGACY_AMINO_JSON",
        "wrong key",
        "no mode",
        "no fee",
        "no messages",
        "timeout",
        "fee",
        "name",
        "rate",
        "chain",
        "equivalent",
    ]
    for case in cases:
        app = deepcopy(original)
        if case == "chain":
            request = msg(5, body.replace(msg(2, chain), msg(2, chain + b"x"), 1))
        else:
            edit(app["genutil"]["gen_txs"][0], case)
            request = msg(
                5, body.replace(msg(5, raw), msg(5, json.dumps(app).encode()), 1)
            )
        ok = case == "equivalent"
        requests = [request, first, commit, msg(3)] if ok else [request]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "log"
            actual = execute(requests, path)
            assert expected == actual, (
                net,
                case,
                str(expected)[:250],
                str(actual)[:250],
            )
            assert actual[0][0] == (6 if ok else 1), (net, case)
            if ok:
                assert execute([msg(3)], path) == expected[-1:]
            else:
                # A rejected genesis must not become a journal entry.
                assert execute([init], path)[0][0] == 6
    print(net, len(cases), "genesis authorization cases matched")


def fixture(net, key=None):
    """An independently signed gentx uses account zero, even for account one."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from signed_check import address, public
    from signed_rewards import operator

    init, first, commit = history(net)[:3]
    body = next(fields(init))[1]
    raw = dict(fields(body))[5]
    app = json.loads(raw)
    key = key or ec.generate_private_key(ec.SECP256K1())
    sender = address(key)
    account, other = app["auth"]["accounts"][:2]
    old = account["address"]
    account.update(address=sender.decode(), account_number="1", sequence="1")
    other["account_number"] = "0"
    for balance in app["bank"]["balances"]:
        if balance["address"] == old:
            balance["address"] = sender.decode()
    tx = app["genutil"]["gen_txs"][0]
    tx["body"].update(memo="validator", timeout_height="2")
    item = tx["body"]["messages"][0]
    item["validator_address"] = operator(sender).decode()
    item["description"]["moniker"] = "test"
    signer = tx["auth_info"]["signer_infos"][0]
    signer["sequence"] = "1"
    signer["public_key"]["key"] = base64.b64encode(public(key)).decode()
    return body, raw, app, key, sender, first, commit


def fresh(net):
    from signed_check import sign
    from signed_registration import register

    body, raw, app, key, sender, first, commit = fixture(net)
    tx = app["genutil"]["gen_txs"][0]
    item = tx["body"]["messages"][0]
    message = register(
        sender,
        base64.b64decode(item["pubkey"]["key"]),
        amount=item["value"]["amount"].encode(),
        minimum=item["min_self_delegation"].encode(),
        commission=(10, 20, 1),
    )
    for number in (1, 0):
        signed = sign(
            key,
            sender,
            seq=1,
            account=number,
            chain=dict(fields(body))[2],
            timeout=2,
            memo=b"validator",
            messages=[message],
            fee_amount=500000,
        )
        tx["signatures"] = [base64.b64encode(dict(fields(signed))[3]).decode()]
        req = msg(5, body.replace(msg(5, raw), msg(5, json.dumps(app).encode())))
        requests = [req] if number else [req, first, commit, msg(3)]
        want = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))]
        got = execute(requests)
        assert want == got, (net, number, str(want)[:250], str(got)[:250])
        assert want[0][0] == (1 if number else 6), str(want[0])[:220]
    print(net, "fresh validator signature and account number checks matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        fresh(net)
        run(net)
