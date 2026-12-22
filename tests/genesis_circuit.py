"""Genutil routes messages before circuit grants and disabled URLs are imported."""

from genesis_transfers import run
from protocol import msg, num
from signed_spend import any_msg

TARGET = "/cosmos.staking.v1beta1.MsgCreateValidator"


def configure(g, addr):
    g["circuit"] = {
        "account_permissions": [
            {"address": addr.decode(), "permissions": {"level": "LEVEL_SUPER_ADMIN"}}
        ],
        "disabled_type_urls": [TARGET],
    }


def cases(sender, recipient, create):
    def call(kind, targets=(TARGET,)):
        url = f"/cosmos.circuit.v1.Msg{kind}CircuitBreaker"
        obj = {"@type": url}
        raw = msg(1, sender)
        if kind == "Authorize":
            obj.update(
                granter=sender.decode(),
                grantee=recipient.decode(),
                permissions={"level": "LEVEL_ALL_MSGS"},
            )
            raw += msg(2, recipient) + msg(3, num(1, 2))
        else:
            obj.update(authority=sender.decode(), msg_type_urls=list(targets))
            raw += b"".join(
                msg(2 if kind == "Trip" else 3, x.encode()) for x in targets
            )
        return obj, any_msg(url.encode(), raw)

    return [
        ("register", [[create]], True),
        ("grant", [[call("Authorize")]], False),
        ("trip", [[call("Trip")]], False),
        ("reset", [[create, call("Reset")]], False),
        ("empty trip", [[call("Trip", ()), create]], True),
        ("empty reset", [[call("Reset", ()), create]], True),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases, configure)
