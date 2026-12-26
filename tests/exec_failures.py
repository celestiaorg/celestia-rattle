"""Failures of the messages inside MsgExec: the code and log of the wrapped message.

A MultiSend fails on a bad input address before its number of signers counts.
A module error with code 11 is not the out-of-gas error of the SDK. The checks
of nested parameters go into each message before they look at the next one.
"""

from protocol import msg, num
from proven_state import run
from signed_spend import any_msg, coin

SEND = b"/cosmos.bank.v1beta1.MsgMultiSend"
PROPOSAL = b"/cosmos.gov.v1.MsgSubmitProposal"
PARAMS = b"/cosmos.consensus.v1.MsgUpdateParams"
ISM = b"/hyperlane.core.interchain_security.v1.MsgCreate"
NOOP = b"0x" + b"router_ism".hex().encode().ljust(64, b"0")


def build(a, b, claim):
    side = lambda who: msg(1, who) + msg(2, coin(1))
    route = msg(2, msg(1, NOOP) + num(2, 1))
    limit = any_msg(PARAMS, msg(1, a))

    def pay(*sources):
        return any_msg(
            SEND, b"".join(msg(1, side(s)) for s in sources) + msg(2, side(b))
        )

    def propose(*items):
        return any_msg(PROPOSAL, b"".join(msg(1, item) for item in items) + msg(3, a))

    def execute(*items):
        inner = b"".join(msg(2, item) for item in items)
        return any_msg(b"/cosmos.authz.v1beta1.MsgExec", msg(1, a) + inner)

    nested = [
        [propose(), limit],
        [limit, propose()],
        [propose(propose(), limit), limit],
        [propose(propose(limit), propose()), propose()],
        [propose(pay(a)), propose()],
    ]
    return [
        any_msg(ISM + b"NoopIsm", msg(1, a)),
        execute(pay()),
        execute(pay(a, a)),
        execute(pay(a, b)),
        execute(pay(b"x", a)),
        execute(pay(a, b"x")),
        execute(pay(a, b"")),
        execute(any_msg(ISM + b"RoutingIsm", msg(1, a) + route + route)),
    ], [execute(*items) for items in nested]


if __name__ == "__main__":
    run("exec-failures", lambda *args: build(*args)[0])
    # Later versions refuse a proposal inside MsgExec before these checks.
    for i in range(5):
        one = lambda *args, i=i: build(*args)[1][i : i + 1]
        run(f"exec-nested-{i}", one, versions=[9])
