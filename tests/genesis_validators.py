"""Deliver independently signed MsgCreateValidator transactions at height zero."""

import base64
import json
from copy import deepcopy

from genesis_signatures import fixture
from protocol import fields, frame, msg, oracle
from signed_check import execute, sign
from signed_registration import register


def run(net):
    body, raw, original, key, sender, first, commit = fixture(net)
    for case, changes in [
        ("baseline", {}),
        ("threshold", {"rates": (5, 20, 1)}),
        ("limit", {"rates": (60, 60, 10)}),
        ("duplicate", {}),
        ("duplicate sequence", {}),
        ("min", {"minimum": 0}),
        ("large min", {"minimum": 6000000000}),
        ("zero", {"amount": 0}),
        ("negative", {"amount": -1}),
        ("overdraw", {"amount": 100000000000000000}),
        ("bad coin", {"denom": "a"}),
        ("foreign", {"denom": "atom"}),
        ("empty", {"name": ""}),
        ("long", {"name": "x" * 71}),
        ("above max", {"rates": (30, 20, 1)}),
        ("above 100", {"rates": (10, 110, 1)}),
        ("fast change", {"rates": (10, 20, 21)}),
        ("min commission", {"rates": (0, 20, 1)}),
        ("chain max", {"rates": (65, 70, 1)}),
        ("free", {"fee": None}),
        ("tiny", {"fee": 1}),
        ("zero fee", {"fee": 0}),
        ("overfee", {"fee": 100000000000000000}),
        ("different fee coin", {"token": "atom"}),
    ]:
        app = deepcopy(original)
        tx = app["genutil"]["gen_txs"][0]
        item = tx["body"]["messages"][0]
        n = str(changes.get("amount", 5000000000))
        denom = changes.get("denom", "utia")
        minimum = str(changes.get("minimum", 1))
        name = changes.get("name", "test")
        rates = changes.get("rates", (10, 20, 1))
        fee = changes.get("fee", 500000)
        token = changes.get("token", "utia")
        item["value"].update(denom=denom, amount=n)
        item["min_self_delegation"] = minimum
        item["description"]["moniker"] = name
        item["commission"] = {
            k: f"{v // 100}.{v % 100:02d}"
            for k, v in zip(("rate", "max_rate", "max_change_rate"), rates, strict=True)
        }
        tx["auth_info"]["fee"]["amount"] = (
            [] if fee is None else [{"denom": token, "amount": str(fee)}]
        )
        payload = register(
            sender,
            base64.b64decode(item["pubkey"]["key"]),
            denom=denom.encode(),
            amount=n.encode(),
            minimum=minimum.encode(),
            name=name.encode(),
            commission=rates,
        )
        if not name:
            url, content = [v for _, v in fields(payload)]
            from signed_spend import any_msg

            payload = any_msg(url, content.replace(msg(1, msg(1, b"")), msg(1), 1))
        signed = sign(
            key,
            sender,
            seq=1,
            account=0,
            chain=dict(fields(body))[2],
            timeout=2,
            memo=b"validator",
            messages=[payload],
            fee_coins=[] if fee is None else [(token.encode(), fee)],
        )
        tx["signatures"] = [base64.b64encode(dict(fields(signed))[3]).decode()]
        if case.startswith("duplicate"):
            another = deepcopy(tx)
            if case == "duplicate":
                another["auth_info"]["signer_infos"][0]["sequence"] = "2"
                signed = sign(
                    key,
                    sender,
                    seq=2,
                    account=0,
                    chain=dict(fields(body))[2],
                    timeout=2,
                    memo=b"validator",
                    messages=[payload],
                    fee_amount=500000,
                )
                another["signatures"] = [
                    base64.b64encode(dict(fields(signed))[3]).decode()
                ]
            app["genutil"]["gen_txs"].append(another)
        req = msg(5, body.replace(msg(5, raw), msg(5, json.dumps(app).encode())))
        valid = case in ("baseline", "tiny", "threshold", "limit")
        requests = [req, first, commit, msg(3)] if valid else [req]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)
        for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, case, i, x[1][:230], y[1][:230])
        assert expected[0][0] == (6 if valid else 1), (net, case)
    print(net, "validator settings, duplicate registrations and fees matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
