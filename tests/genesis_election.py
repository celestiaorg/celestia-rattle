"""Election order and pool movements for two newly registered validators."""

import base64
import json
from copy import deepcopy
from cryptography.hazmat.primitives.asymmetric import ed25519
from genesis_multiple import two_accounts
from protocol import msg, fields, frame, oracle
from signed_check import execute, public, sign
from signed_registration import register
from signed_rewards import operator
from signed_spend import any_msg, coin


def run(net):
    body, raw, original, keys, senders, first, commit = two_accounts(net)
    ops = list(map(operator, senders))
    template = original["genutil"]["gen_txs"][0]
    pks = [
        ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        for _ in keys
    ]

    def create(i, n):
        item = deepcopy(template["body"]["messages"][0])
        item["validator_address"] = ops[i].decode()
        item["pubkey"]["key"] = base64.b64encode(pks[i]).decode()
        item["value"]["amount"] = str(n)
        return item, register(
            senders[i], pks[i], amount=str(n).encode(), commission=(10, 20, 1)
        )

    def move(n):
        url = "/cosmos.staking.v1beta1.MsgBeginRedelegate"
        data = msg(1, senders[0]) + msg(2, ops[0]) + msg(3, ops[1]) + msg(4, coin(n))
        return {
            "@type": url,
            "delegator_address": senders[0].decode(),
            "validator_src_address": ops[0].decode(),
            "validator_dst_address": ops[1].decode(),
            "amount": {"denom": "utia", "amount": str(n)},
        }, any_msg(url.encode(), data)

    def signed(i, seq, pair):
        item, wire = pair
        tx = deepcopy(template)
        tx["body"]["messages"] = [item]
        signer = tx["auth_info"]["signer_infos"][0]
        signer["sequence"] = str(seq)
        signer["public_key"]["key"] = base64.b64encode(public(keys[i])).decode()
        data = sign(
            keys[i],
            senders[i],
            seq=seq,
            account=0,
            chain=dict(fields(body))[2],
            timeout=2,
            memo=b"validator",
            messages=[wire],
            fee_amount=500000,
        )
        tx["signatures"] = [base64.b64encode(dict(fields(data))[3]).decode()]
        return tx

    def grant():
        url = "/cosmos.authz.v1beta1.MsgGrant"
        kind = "/cosmos.authz.v1beta1.GenericAuthorization"
        target = "/cosmos.staking.v1beta1.MsgCreateValidator"
        obj = {
            "@type": url,
            "granter": senders[0].decode(),
            "grantee": senders[1].decode(),
            "grant": {"authorization": {"@type": kind, "msg": target}},
        }
        authorization = any_msg(kind.encode(), msg(1, target.encode()))
        wire = msg(1, senders[0]) + msg(2, senders[1]) + msg(3, msg(1, authorization))
        return obj, any_msg(url.encode(), wire)

    def delegated(i, actions, scaled=True):
        for item, _ in actions if scaled else []:
            item["commission"].update(
                rate="100000000000000000",
                max_rate="200000000000000000",
                max_change_rate="10000000000000000",
            )
        url = "/cosmos.authz.v1beta1.MsgExec"
        obj = {
            "@type": url,
            "grantee": senders[i].decode(),
            "msgs": [item for item, _ in actions],
        }
        wire = msg(1, senders[i]) + b"".join(msg(2, action) for _, action in actions)
        return obj, any_msg(url.encode(), wire)

    for name, cap, power, move_amount in [
        ("decimal", 2, 4, 0),
        ("self", 2, 4, 0),
        ("granted", 2, 4, 0),
        ("mixed", 2, 4, 0),
        ("duplicate", 2, 4, 0),
        ("unfunded", 2, 4, 0),
        ("missing", 2, 4, 0),
        ("both", 2, 4, 0),
        ("tie", 2, 5, 0),
        ("cutoff", 1, 5, 0),
        ("second", 1, 6, 0),
        ("first", 1, 4, 0),
        ("none", 0, 4, 0),
        ("switch", 1, 4, 2000000),
        ("redelegate", 2, 4, 2000000),
        ("exit", 2, 4, 5000000),
        ("overdraw", 2, 4, 5000001),
    ]:
        app = deepcopy(original)
        app["staking"]["params"]["max_validators"] = cap
        txs = [
            signed(0, 1, create(0, 5000000)),
            signed(1, 2, create(1, power * 1000000)),
        ]
        if name in ("self", "decimal"):
            txs = [signed(0, 1, delegated(0, [create(0, 5000000)], name != "decimal"))]
        elif name in ("granted", "mixed", "missing", "duplicate", "unfunded"):
            actions = [create(0, 10**17 if name == "unfunded" else 5000000)]
            if name == "mixed":
                actions.append(create(1, 4000000))
            if name == "duplicate":
                actions *= 2
            txs = [] if name == "missing" else [signed(0, 1, grant())]
            txs.append(signed(1, 2, delegated(1, actions)))
        if move_amount:
            txs.append(signed(0, 2, move(move_amount)))
        app["genutil"]["gen_txs"] = txs
        req = msg(5, body.replace(msg(5, raw), msg(5, json.dumps(app).encode())))
        valid = name not in (
            "exit",
            "overdraw",
            "missing",
            "duplicate",
            "unfunded",
            "decimal",
        )
        requests = [req, first, commit, msg(3)] if valid else [req]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)
        for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, name, i, x[1][:180], y[1][:180])
        assert expected[0][0] == (6 if valid else 1), (net, name, expected[0][1][:200])
    print(net, "17 direct and delegated validator elections matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
