"""Dynamic signer decoding in authz and proposal messages."""

from protocol import msg
from signed_gov import configure
from signed_spend import any_msg, coin
from signed_scenario import compare
from safe_queries import request
from signed_transfer_errors import send
from simulate_devnets import queries


def scenario(a, b, keys, tx, legacy):
    bad = b"\xff"
    actions = [
        request(a, (bad, b"")),
        send(a, memo=bad),
        send(a, recipient=bad),
        any_msg(b"/celestia.signal.v1.MsgTryUpgrade", msg(1, bad)),
    ]
    cases = []
    for action in actions:
        for item in (
            any_msg(b"/cosmos.authz.v1beta1.MsgExec", msg(1, a) + msg(2, action)),
            any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                msg(1, action)
                + msg(2, coin(100000))
                + msg(3, a)
                + msg(5, b"t")
                + msg(6, b"s"),
            ),
        ):
            cases.append(tx(0, len(cases), item))

    def probe(h):
        return [q for item in cases for q in queries(item)] if h == 1 else []

    return [[], cases], [1] * 7 + [12], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
