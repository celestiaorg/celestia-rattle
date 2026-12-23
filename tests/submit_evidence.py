"""Compare historical evidence imports and signed MsgSubmitEvidence failures."""

from functools import partial
from hashlib import sha256
from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from signed_evidence import query

EQUIV = b"/cosmos.evidence.v1beta1.Equivocation"
SUBMIT = b"/cosmos.evidence.v1beta1.MsgSubmitEvidence"


def record(
    height=1, time=num(1, 1709164800) + num(2, 123456789), power=42, cons=b"validator"
):
    return num(1, height) + msg(2, time) + num(3, power) + msg(4, cons)


def configure(g, a, b):
    g["evidence"]["evidence"] = [
        {
            "@type": EQUIV.decode(),
            "height": "1",
            "time": "2024-02-29T00:00:00.123456789Z",
            "power": "42",
            "consensus_address": "validator",
        }
    ]


def scenario(a, b, keys, tx, legacy, delegated=False):
    items = [
        None,
        record(time=b""),
        record(height=0),
        record(power=0),
        record(cons=b""),
        record(height=2),
        record(),
    ]
    cases = []
    for i, e in enumerate(items):
        body = msg(1, a)
        if e is not None:
            body += msg(2, any_msg(EQUIV, e))
        action = any_msg(SUBMIT, body)
        if delegated:
            action = any_msg(
                b"/cosmos.authz.v1beta1.MsgExec", msg(1, a) + msg(2, action)
            )
        cases.append([tx(0, i, action)])
    return (
        cases,
        [3, 3, 3, 3, 3, 111222, 5],
        lambda h: [
            query(h),
            *[
                query(h, b"Evidence", msg(2, key))
                for key in (
                    sha256(record()).hexdigest().encode(),
                    b"",
                    b"zz",
                    b"1",
                    b"00",
                    b"00" * 32,
                )
            ],
        ],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
        compare(net, partial(scenario, delegated=True), configure)
