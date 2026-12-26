"""Signed bank and vesting operations interleaved with genesis registration."""

import base64
import json
from copy import deepcopy
from genesis_signatures import fixture
from protocol import fields, frame, msg, num, oracle
from signed_check import bech32, execute, sign
from signed_registration import register
from signed_spend import any_msg, coin
from test_bank import send
from test_multisend import multi


def coins(n):
    return [{"denom": "utia", "amount": str(n)}]


def grants(sender, recipient, create):
    send_type = "/cosmos.bank.v1beta1.MsgSend"

    def action(fee=False, revoke=False, to=recipient):
        name = "MsgRevoke" if revoke else "MsgGrant"
        module = "feegrant" if fee else "authz"
        url = f"/cosmos.{module}.v1beta1.{name}" + ("Allowance" if fee else "")
        item = {"@type": url, "granter": sender.decode(), "grantee": to.decode()}
        raw = msg(1, sender) + msg(2, to)
        if revoke and not fee:
            item["msg_type_url"] = send_type
            raw += msg(3, send_type.encode())
        elif not revoke and fee:
            kind = "/cosmos.feegrant.v1beta1.BasicAllowance"
            item["allowance"] = {"@type": kind, "spend_limit": coins(900000)}
            raw += msg(3, any_msg(kind.encode(), msg(1, coin(900000))))
        elif not revoke:
            kind = "/cosmos.authz.v1beta1.GenericAuthorization"
            item["grant"] = {"authorization": {"@type": kind, "msg": send_type}}
            raw += msg(3, msg(1, any_msg(kind.encode(), msg(1, send_type.encode()))))
        return (item, any_msg(url.encode(), raw))

    allow = action(True)
    grant = action()
    return [
        ("grant", [[grant, create]], True),
        ("allow", [[allow, create]], True),
        ("both", [[create, allow, grant]], True),
        ("replace", [[grant], [grant, create]], True),
        ("revoke", [[grant, create], [action(revoke=True)]], True),
        ("cancel", [[allow], [create, action(True, True)]], True),
        ("missing grant", [[action(revoke=True), create]], False),
        ("missing allowance", [[action(True, True), create]], False),
        ("duplicate allowance", [[allow, create, allow]], False),
        ("self grant", [[action(to=sender), create]], False),
        ("self allowance", [[action(True, to=sender), create]], False),
    ]


def run(net, scenarios=None, configure=None, signing_key=None):
    body, raw, original, key, sender, first, commit = fixture(net, signing_key)
    if configure:
        configure(original, sender)
    template = original["genutil"]["gen_txs"][0]
    item = template["body"]["messages"][0]
    create = (
        item,
        register(
            sender,
            base64.b64decode(item["pubkey"]["key"]),
            amount=b"5000000000",
            minimum=item["min_self_delegation"].encode(),
            name=b"test",
            commission=(10, 20, 1),
        ),
    )

    recipient = bech32(bytes([77]) * 20)

    def move(to=recipient, n=42):
        return (
            {
                "@type": "/cosmos.bank.v1beta1.MsgSend",
                "from_address": sender.decode(),
                "to_address": to.decode(),
                "amount": coins(n),
            },
            send(sender, to, n),
        )

    def split(total):
        from test_bank import B

        def row(addr, n):
            return {"address": addr.decode(), "coins": coins(n)}

        return (
            {
                "@type": "/cosmos.bank.v1beta1.MsgMultiSend",
                "inputs": [row(sender, total)],
                "outputs": [row(B, 70), row(sender, 10), row(B, 20)],
            },
            multi(sender, total=total),
        )

    def vest(delayed, start=1800000000):
        url = b"/cosmos.vesting.v1beta1.MsgCreateVestingAccount"
        data = (
            dict(fields(send(sender, recipient, 42)))[2]
            + num(4, 1900000000)
            + (num(5, 1) if delayed else b"")
            + (num(6, start) if start else b"")
        )
        return (
            {
                "@type": url.decode(),
                "from_address": sender.decode(),
                "to_address": recipient.decode(),
                "amount": coins(42),
                "start_time": str(start),
                "end_time": "1900000000",
                "delayed": delayed,
            },
            any_msg(url, data),
        )

    cases = (
        scenarios(sender, recipient, create)
        if scenarios
        else [
            *grants(sender, recipient, create),
            ("before", [[move(), create]], True),
            ("after", [[create, move()]], True),
            ("alone", [[move()]], True),
            ("multiple", [[move(), move(), create, move()]], True),
            ("separate", [[create], [move()]], True),
            ("self", [[move(sender), create]], True),
            (
                "existing",
                [[create, move(original["auth"]["accounts"][1]["address"].encode())]],
                True,
            ),
            ("split", [[create, split(100)]], True),
            ("vesting", [[vest(False), create]], True),
            ("delayed", [[create, vest(True)]], True),
            ("zero start", [[vest(False, 0), create]], False),
            ("duplicate vesting", [[move(), vest(True), create]], False),
            ("overdraw", [[create, move(n=10**17)]], False),
            ("disabled", [[move(), create]], False),
            ("zero", [[move(n=0), create]], False),
            ("unbalanced", [[split(101), create]], False),
        ]
    )
    for name, groups, valid in cases:
        app = deepcopy(original)
        if name == "disabled":
            app["bank"]["params"]["default_send_enabled"] = False
        txs = []
        for seq, group in enumerate(groups, 1):
            tx = deepcopy(template)
            tx["body"]["messages"] = [j for j, _ in group]
            tx["auth_info"]["signer_infos"][0]["sequence"] = str(seq)
            signed = sign(
                key,
                sender,
                seq=seq,
                account=0,
                chain=dict(fields(body))[2],
                timeout=2,
                memo=b"validator",
                messages=[w for _, w in group],
                fee_amount=500000,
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
            assert x == y or x[0] == y[0] == 1, (net, name, i, x[1][:230], y[1][:230])
        assert expected[0][0] == (6 if valid else 1), (net, name, expected[0][1][:200])
    print(net, len(cases), "signed genesis cases matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
