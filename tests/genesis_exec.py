"""Spend grants across signed genesis transactions before module imports."""

import base64
import json
from copy import deepcopy
from genesis_multiple import two_accounts
from genesis_transfers import coins
from signed_check import sign, execute, public
from signed_spend import any_msg, coin
from protocol import msg, fields, frame, oracle
from test_bank import send


def run(net):
    body, raw, original, keys, (a, b), first, commit = two_accounts(net)

    def grant(fee):
        module = "feegrant" if fee else "authz"
        name = "MsgGrantAllowance" if fee else "MsgGrant"
        url = f"/cosmos.{module}.v1beta1.{name}"
        kind = (
            "/cosmos.feegrant.v1beta1.BasicAllowance"
            if fee
            else "/cosmos.bank.v1beta1.SendAuthorization"
        )
        n = 500000 if fee else 100
        allowance = {"@type": kind, "spend_limit": coins(n)}
        encoded = any_msg(kind.encode(), msg(1, coin(n)))
        item = {"@type": url, "granter": a.decode(), "grantee": b.decode()}
        if fee:
            item["allowance"] = allowance
        else:
            item["grant"] = {"authorization": allowance}
            encoded = msg(1, encoded)
        return item, any_msg(url.encode(), msg(1, a) + msg(2, b) + msg(3, encoded))

    def delegated(amounts, self_send):
        url = "/cosmos.authz.v1beta1.MsgExec"
        actions = []
        payload = msg(1, b)
        sender, dest = (b, a) if self_send else (a, b)
        for n in amounts:
            actions.append(
                {
                    "@type": "/cosmos.bank.v1beta1.MsgSend",
                    "from_address": sender.decode(),
                    "to_address": dest.decode(),
                    "amount": coins(n),
                }
            )
            payload += msg(2, send(sender, dest, n))
        return {"@type": url, "grantee": b.decode(), "msgs": actions}, any_msg(
            url.encode(), payload
        )

    for case, amounts, valid in [
        ("partial", [37], True),
        ("exact", [100], True),
        ("multiple", [45, 55], True),
        ("sponsored", [23], True),
        ("self", [1], True),
        ("missing", [15], False),
        ("over", [101], False),
        ("aggregate", [30, 71], False),
        ("depleted", [100, 1], False),
        ("failed", [10**17], False),
        ("zero", [0], False),
        ("negative", [-1], False),
        ("empty", [], False),
    ]:
        app = deepcopy(original)
        template = app["genutil"]["gen_txs"][0]
        txs = []
        for i, sender in enumerate((a, b)):
            if not i and case in ("missing", "self", "failed"):
                continue
            sponsored = case == "sponsored"
            actions = (
                [delegated(amounts, case in ("self", "failed"))]
                if i
                else [grant(False)]
            )
            if not i and sponsored:
                actions.append(grant(True))
            granter = a if i and sponsored else b""
            tx = deepcopy(template)
            tx["body"]["messages"] = [item for item, _ in actions]
            tx["auth_info"]["fee"]["granter"] = granter.decode()
            signer = tx["auth_info"]["signer_infos"][0]
            signer["sequence"] = str(i + 1)
            signer["public_key"]["key"] = base64.b64encode(public(keys[i])).decode()
            signed = sign(
                keys[i],
                sender,
                seq=i + 1,
                account=0,
                chain=dict(fields(body))[2],
                timeout=2,
                memo=b"validator",
                messages=[wire for _, wire in actions],
                fee_amount=500000,
                granter=granter,
            )
            tx["signatures"] = [base64.b64encode(dict(fields(signed))[3]).decode()]
            txs.append(tx)
        app["genutil"]["gen_txs"] = txs
        req = msg(5, body.replace(msg(5, raw), msg(5, json.dumps(app).encode())))
        requests = [req, first, commit, msg(3)] if valid else [req]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)
        for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
            # celestia-rs does not copy every error text of Go.
            assert x == y or x[0] == y[0] == 1, (net, case, i, x[1][:280], y[1][:280])
        assert expected[0][0] == (6 if valid else 1), (net, case, expected[0][1][:200])
    print(net, "13 genesis authorization spends matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
