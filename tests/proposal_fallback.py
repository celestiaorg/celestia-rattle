"""PrepareProposal must distinguish ignored transactions from handler aborts."""

from protocol import fields, msg, num
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send
from test_payment import sample


def scenario(a, b, keys, tx, legacy):
    good = tx(0, 0, send(a, b, 1))
    client = any_msg(b"/ibc.lightclients.solomachine.v3.ClientState", b"")
    create = any_msg(b"/ibc.core.client.v1.MsgCreateClient", msg(1, client))
    body = msg(1, dict(fields(good))[1])
    fee = msg(2, msg(2))
    invalid_granter = tx(0, 0, send(a, b, 1), granter=b"bad")
    items = [
        invalid_granter,
        b"",
        b"abc",
        msg(1),
        msg(2),
        msg(1) + msg(2),
        body,
        body + msg(2),
        body + fee,
        msg(1) + fee,
        body + body,
        msg(1, msg(1, create)),
        sample(),
        sample(declared=42),
    ]
    proposals = []
    for bad in items:
        for seq in [[bad], [bad, good], [good, bad, b"abc"]]:
            proposals.append(
                msg(
                    16, num(1, 1_000_000) + b"".join(msg(2, x) for x in seq) + num(5, 2)
                )
            )
    proposals.append(msg(8, msg(1, invalid_granter)))
    return (
        [[], [invalid_granter, good]],
        [111222, 0],
        lambda h: proposals if h == 1 else [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        # Go v10 drops payments that ProcessProposal refuses; celestia-rs does not.
        compare(net, scenario, recorded="proposal-fallback", logs=False)
