"""Check serde field names and value types in protobuf JSON gentxs."""

import json
from protocol import fields, msg, frame, oracle
from signed_check import execute
from signed_redelegation import history


def mutations(tx):
    b = tx["body"]
    m = b["messages"][0]
    info = tx["auth_info"]
    signer = info["signer_infos"][0]
    for name, obj in [
        ("tx", tx),
        ("body", b),
        ("message", m),
        ("coin", m["value"]),
        ("auth", info),
        ("fee", info["fee"]),
        ("commission", m["commission"]),
        ("validator key", m["pubkey"]),
        ("key", signer["public_key"]),
        ("mode", signer["mode_info"]),
    ]:
        yield name, obj, "extra", True
    yield "both", m, "validatorAddress", m["validator_address"]
    for value in (
        None,
        42,
        "/unknown.Msg",
        "cosmos.staking.v1beta1.MsgCreateValidator",
    ):
        yield "type", m, "@type", value
    for key, obj, values in [
        (
            "messages",
            b,
            [
                {},
                "a",
                None,
                [3],
                [{"@type": "/cosmos.bank.v1beta1.MsgSend", "test": 0}],
            ],
        ),
        ("memo", b, [False, 1, {}, [], None]),
        ("rate", m["commission"], ["xyz", "1.", "1.2.3", 5, None]),
        ("signatures", tx, [[42]]),
    ]:
        for value in values:
            yield key, obj, key, value


def run(net):
    init = history(net)[0]
    body = next(fields(init))[1]
    raw = dict(fields(body))[5]
    original = json.loads(raw)
    tx = original["genutil"]["gen_txs"][0]
    for i, (name, obj, field, value) in enumerate(mutations(tx), 1):
        prior = obj.copy()
        obj[field] = value
        req = msg(5, body.replace(msg(5, raw), msg(5, json.dumps(original).encode())))
        obj.clear()
        obj.update(prior)
        expected = next(fields(oracle(frame(req))[0][1]))
        actual = execute([req])[0]
        assert expected[0] == 1 and actual == expected, (
            net,
            i,
            name,
            value,
            expected[1][:240],
            actual[1][:240],
        )
    print(net, i, "protobuf JSON errors matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
