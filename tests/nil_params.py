"""Module parameters without a decimal, or with a very large one, as Go."""

from protocol import msg, num
from signed_spend import any_msg
from voted import GOV, run

REWARDS = b"/cosmos.distribution.v1beta1.MsgUpdateParams"
SLASHING = b"/cosmos.slashing.v1beta1.MsgUpdateParams"
STAKING = b"/cosmos.staking.v1beta1.MsgUpdateParams"
MINFEE = b"/celestia.minfee.v1.MsgUpdateMinfeeParams"
HUGE = b"9" * 90


def update(url, params):
    return any_msg(url, msg(1, GOV) + msg(2, params))


def execute(*items):
    """The parts of a MsgExec stay as sent, so that Go decodes nil here."""
    body = msg(1, GOV) + b"".join(msg(2, m) for m in items)
    return any_msg(b"/cosmos.authz.v1beta1.MsgExec", body)


def slashing(values):
    first, *rest = [msg(k, v) if v else b"" for k, v in zip((2, 4, 5), values)]
    return num(1, 100) + first + msg(3, num(1, 60)) + b"".join(rest)


def staking(rate):
    p = msg(1, num(1, 337 * 3600)) + num(2, 100) + num(3, 7) + num(4, 100)
    return p + msg(5, b"utia") + (msg(6, rate) if rate else b"")


def build(a, b, validator, version):
    items = [
        update(REWARDS, b""),
        update(REWARDS, msg(1, b"0")),
        update(REWARDS, msg(1, HUGE)),
        update(REWARDS, msg(1, b"-" + HUGE)),
        update(REWARDS, msg(1, b"0") + msg(2, HUGE)),
        update(REWARDS, msg(2, b"0") + msg(3, b"0")),
        update(STAKING, staking(b"")),
        update(STAKING, staking(HUGE)),
        update(MINFEE, b""),
    ]
    for i in range(3):
        for value in (b"", HUGE, b"-" + HUGE):
            values = [b"0"] * 3
            values[i] = value
            items.append(update(SLASHING, slashing(values)))
    # Later versions refuse a MsgExec inside a proposal.
    forms = [execute, lambda m: m] if version == 9 else [lambda m: m]
    return [[f(m)] for m in items for f in forms] + [
        [update(MINFEE, msg(1, HUGE))]
    ]


if __name__ == "__main__":
    run("nil-params", build)
