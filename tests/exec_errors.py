"""Check delegated message text in failed deliveries and simulations."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def execute(action):
        return any_msg(b"/cosmos.authz.v1beta1.MsgExec", msg(1, a) + msg(2, action))

    def vote(version):
        return any_msg(
            b"/cosmos.gov." + version + b".MsgVote",
            num(1, 999)
            + msg(2, a)
            + num(3, 1)
            + (msg(4, b'test\n"\\\xc3\xa9') if version == b"v1" else b""),
        )

    actions = [
        vote(b"v1"),
        vote(b"v1beta1"),
        send(a, b, 1000001),
        any_msg(b"/cosmos.feegrant.v1beta1.MsgRevokeAllowance", msg(1, a) + msg(2, b)),
        any_msg(
            b"/cosmos.authz.v1beta1.MsgRevoke",
            msg(1, a) + msg(2, b) + msg(3, b"/cosmos.bank.v1beta1.MsgSend"),
        ),
        any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, msg(1, b"utia") + msg(2, b"2000000")) + msg(2, a),
        ),
    ]
    raw = [tx(0, i, execute(action)) for i, action in enumerate(actions)]

    def probe(h):
        return [q for t in raw for q in queries(t)] if h == 1 else []

    return [[], raw], [3, 3, 5, 38, 2, 5], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
