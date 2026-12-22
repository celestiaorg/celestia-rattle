"""Deliver messages before the evidence and transfer genesis importers."""

from genesis_transfers import run, coins
from submit_evidence import EQUIV, SUBMIT, record, configure as evidence
from protocol import msg, num
from signed_spend import any_msg, coin


def configure(g, a):
    evidence(g, a, a)


def cases(sender, recipient, create):
    user = sender.decode()

    def submit(kind):
        obj = {"@type": SUBMIT.decode(), "submitter": user}
        raw = msg(1, sender)
        if kind != "missing":
            h = 2 if kind == "different" else 1
            addr = "" if kind == "empty" else "validator"
            obj["evidence"] = {
                "@type": EQUIV.decode(),
                "height": str(h),
                "power": "42",
                "time": "2024-02-29T00:00:00.123456789Z",
                "consensus_address": addr,
            }
            data = record(height=h)
            if not addr:
                data = data[: -len(msg(4, b"validator"))]
            raw += msg(2, any_msg(EQUIV, data))
        return obj, any_msg(SUBMIT, raw)

    transfer = "/ibc.applications.transfer.v1.MsgTransfer"
    sent = {
        "@type": transfer,
        "source_port": "transfer",
        "source_channel": "channel-0",
        "token": coins(5)[0],
        "sender": user,
        "receiver": "b",
        "timeout_height": {},
        "timeout_timestamp": "1900000000000000000",
    }
    body = (
        msg(1, b"transfer")
        + msg(2, b"channel-0")
        + msg(3, coin(5))
        + msg(4, sender)
        + msg(5, b"b")
        + msg(6)
        + num(7, 1900000000000000000)
    )
    pay = sent, any_msg(transfer.encode(), body)

    def privileged(url, fields, body=b"", signer="authority"):
        return {"@type": url, signer: user, **fields}, any_msg(
            url.encode(), msg(1, sender) + body
        )

    cancel = privileged("/cosmos.upgrade.v1beta1.MsgCancelUpgrade", {})
    spend = privileged(
        "/cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
        dict(recipient=recipient.decode(), amount=coins(5)),
        msg(2, recipient) + msg(3, coin(5)),
    )
    enable = privileged(
        "/cosmos.bank.v1beta1.MsgSetSendEnabled",
        dict(use_default_for=["utia"]),
        msg(3, b"utia"),
    )
    params = privileged(
        "/ibc.applications.transfer.v1.MsgUpdateParams",
        dict(params=dict(send_enabled=True, receive_enabled=True)),
        msg(2, num(1, 1) + num(2, 1)),
        signer="signer",
    )
    return [
        (kind, [[create, submit(kind)]], False)
        for kind in ("missing", "empty", "same", "different")
    ] + [
        ("payment", [[create, pay]], False),
        ("cancel", [[cancel]], False),
        ("spend", [[spend]], False),
        ("enable", [[enable]], False),
        ("transfer params", [[params]], False),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases, configure)
