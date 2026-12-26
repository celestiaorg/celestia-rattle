"""Compare SDK validation of Tendermint headers and misbehaviour before fees."""

import sys

from commit_vectors import corpus
from protocol import fields, msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries

PREFIX = b"/ibc.lightclients.tendermint.v1."
CLIENT = b"07-tendermint-90"


def replace(raw, field, value):
    return (
        b"".join(
            (msg if isinstance(v, bytes) else num)(k, v)
            for k, v in fields(raw)
            if k != field
        )
        + value
    )


def signed_header():
    cases = corpus("light/verifier")["cases"]
    c = next(c for c in cases if not c["err"] and c["label"].endswith("/valid"))
    return bytes.fromhex(c["untrusted"])


def valid_header():
    raw = signed_header()
    return raw + msg(3, num(2, 1)) + msg(4, dict(fields(raw))[2])


def samples():
    raw = signed_header()
    block = dict(fields(raw))
    signed, vals = block[1], block[2]
    h, commit = (dict(fields(signed))[i] for i in (1, 2))
    trusted = num(2, 1)
    tail = msg(3, trusted) + msg(4, vals)
    valid = raw + tail

    def pair(one, two, ident=CLIENT):
        return msg(1, ident) + msg(2, one) + msg(3, two)

    def item(header=h, votes=commit):
        return msg(1, msg(1, header) + msg(2, votes)) + msg(2, vals) + tail

    headers = [
        b"",
        msg(1),
        msg(1, msg(1)),
        msg(1, msg(1, h)),
        msg(1, msg(1, h) + msg(2)),
        msg(1, signed) + tail,
        valid,
        raw + msg(3, num(2, 20)),
    ]
    for tag, value in [
        (1, num(1, 10)),
        (2, b"x" * 51),
        (5, msg(2, num(1, 2050))),
        (5, msg(1, b"x")),
        (5, msg(2, msg(2, b"x"))),
        *[(i, b"x") for i in (6, 7, 8, 9, 10, 12, 13, 14)],
    ]:
        headers.append(item(replace(h, tag, msg(tag, value))))
    for height in (0, 2**64 - 1, 25):
        headers.append(item(replace(h, 3, num(3, height))))
    for tag, value in [
        (1, num(1, 2**64 - 1)),
        (2, num(2, 2**64 - 1)),
        (3, b""),
        (4, b""),
        (3, msg(3, msg(1, b"x" * 32))),
    ]:
        headers.append(item(votes=replace(commit, tag, value)))
    sig = next(v for k, v in fields(commit) if k == 4)
    for value in (
        b"",
        num(1, 1) + msg(2, b"x"),
        num(1, 1) + msg(3),
        num(1, 1) + msg(4, b"x"),
        num(1, 2),
        replace(sig, 4, b""),
        replace(sig, 4, msg(4, b"a" * 65)),
    ):
        headers.append(item(votes=replace(commit, 4, msg(4, value))))
    validator = next(v for k, v in fields(vals) if k == 1)
    for value in (
        b"",
        msg(1),
        msg(1, msg(2, msg(1))),
        msg(1, validator),
        msg(2, validator),
        replace(vals, 1, msg(1, replace(validator, 1, msg(1, b"x")))),
        replace(vals, 1, msg(1, replace(validator, 3, num(3, 2**64 - 1)))),
        replace(vals, 1, msg(1, replace(validator, 3, num(3, 2**61)))),
        replace(vals, 1, msg(1, validator)),
    ):
        headers.append(msg(1, signed) + msg(2, value) + tail)
    evidence = [
        b"",
        msg(2),
        pair(b"", valid),
        pair(valid, b""),
        pair(msg(3, trusted), valid),
        pair(valid, msg(3, trusted)),
        pair(tail, valid),
        pair(valid, msg(1) + tail),
        pair(valid, item(replace(h, 2, msg(2, b"other")))),
        pair(valid, valid, b"bad"),
        pair(valid, valid),
        pair(valid, item(votes=replace(commit, 4, msg(4, sig)))),
        pair(valid, item(b"")),
    ]
    return [any_msg(PREFIX + b"Header", raw) for raw in headers] + [
        any_msg(PREFIX + b"Misbehaviour", raw) for raw in evidence
    ]


def verifier_headers():
    # Exercise the same headers as the offline light verifier through
    # SDK ValidateBasic, including versions rejected before keeper lookup.
    for item in corpus("light/verifier")["cases"]:
        body = (
            bytes.fromhex(item["untrusted"])
            + msg(3, num(2, 1))
            + msg(4, bytes.fromhex(item["trusted_vals"]))
        )
        yield any_msg(PREFIX + b"Header", body)


def scenario(a, b, keys, tx, legacy):
    def probes(h):
        if h != 1:
            return []
        result = []
        for item in verifier_headers() if "--corpus" in sys.argv else samples():
            update = any_msg(
                b"/ibc.core.client.v1.MsgUpdateClient",
                msg(1, CLIENT) + msg(2, item) + msg(3, a),
            )
            raw = tx(0, 0, update, gas=700000)
            result.extend([*queries(raw), msg(8, msg(1, raw))])
        return result

    return [[], []], [], probes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
