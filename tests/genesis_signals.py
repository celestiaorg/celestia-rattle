"""Signal validator versions and register providers before the first election."""

from functools import partial
from genesis_transfers import run
from protocol import msg, num
from signed_spend import any_msg


def cases(legacy, sender, recipient, create):
    operator = create[0]["validator_address"]

    def signal(version):
        url = "/celestia.signal.v1.MsgSignalVersion"
        raw = msg(1, operator.encode()) + (num(2, version) if version else b"")
        return {
            "@type": url,
            "validator_address": operator,
            "version": str(version),
        }, any_msg(url.encode(), raw)

    def provider(host):
        url = "/celestia.valaddr.v1.MsgSetFibreProviderInfo"
        return {"@type": url, "signer": operator, "host": host}, any_msg(
            url.encode(), msg(1, operator.encode()) + msg(2, host.encode())
        )

    attempt = "/celestia.signal.v1.MsgTryUpgrade"
    upgrade = (
        {"@type": attempt, "signer": sender.decode()},
        any_msg(attempt.encode(), msg(1, sender)),
    )
    announce = signal(10 if legacy else 11)
    rows = [
        ("signal", [[create, announce]], True),
        ("no validator", [[announce]], False),
        ("clear", [[create, announce], [signal(0)]], True),
        ("replace", [[create, announce, signal(12)]], True),
        ("empty try", [[upgrade, create]], True),
        ("try", [[create, announce], [upgrade]], True),
        ("try again", [[create, announce, upgrade, upgrade]], True),
        ("signal after try", [[create, announce, upgrade, announce]], True),
    ]
    if not legacy:
        publish = provider("node.test:9000")
        rows.extend(
            [
                ("provider", [[create, publish]], True),
                (
                    "provider replace",
                    [[create, publish], [provider("node.test:9001")]],
                    True,
                ),
                ("missing provider", [[publish]], False),
                ("invalid provider", [[create, provider("bad")]], False),
                ("signal and publish", [[create, announce, publish]], True),
            ]
        )
    return rows


def imported(g, a):
    from test_slashing import CONS

    g["valaddr"]["fibre_providers"] = [
        dict(
            validator_consensus_address=CONS.decode(),
            info=dict(host="imported.test:9002"),
        )
    ]


def overlap(sender, recipient, create):
    return [
        row
        for row in cases(False, sender, recipient, create)
        if row[0] in ("provider", "provider replace")
    ]


if __name__ == "__main__":
    run("empty", overlap, imported)
    for net in ("empty", "v9-empty"):
        run(net, partial(cases, net == "v9-empty"))
