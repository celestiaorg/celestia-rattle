"""Delegation validates the complete action list before charging grants."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from signed_inputs import multi
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def execute(*actions):
        return any_msg(
            b"/cosmos.authz.v1beta1.MsgExec",
            msg(1, a) + b"".join(msg(2, item) for item in actions),
        )

    def grant():
        auth = any_msg(
            b"/cosmos.authz.v1beta1.GenericAuthorization",
            msg(1, b"/cosmos.bank.v1beta1.MsgSend"),
        )
        return any_msg(
            b"/cosmos.authz.v1beta1.MsgGrant",
            msg(1, a) + msg(2, b) + msg(3, msg(1, auth)),
        )

    mine = send(a, b, 7)
    theirs = send(b, a, 1)
    invalid = any_msg(b"/celestia.blob.v1.MsgPayForBlobs", msg(1, a))
    signal = any_msg(b"/celestia.signal.v1.MsgSignalVersion", msg(1, b"bad"))
    cases = [
        (18, execute()),
        (9, execute(multi(b))),
        (9, execute(multi(a, a, b))),
        (9, execute(multi(a, a, a))),
        (1, execute(send(b"bad", b, 1))),
        (37, execute(invalid)),
        (37, execute(theirs, invalid)),
        (1, execute(mine, signal)),
        (2, execute(mine, theirs)),
        (0, execute(mine, mine)),
        (0, execute(grant())),
        (37, execute(execute(mine))),
    ]
    raw = []
    seq = 0
    for code, item in cases:
        raw.append(tx(0, seq, item))
        if code not in (18, 37):
            seq += 1

    def probe(h):
        if h != 1:
            return []
        return [q for t in raw for q in [*queries(t), msg(8, msg(1, t))]]

    return [[], raw + [tx(0, seq, mine)]], [c for c, _ in cases] + [0], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
