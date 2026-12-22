"""Prost merges split votes and validator fields before application hooks."""

from protocol import fields, frame, msg, num, oracle
from signed_redelegation import history
from signed_check import execute


def split_validator(raw, tag):
    return b"".join(
        msg(tag, msg(k, v) if k == 1 else num(k, v)) for k, v in fields(raw)
    )


def mutate(raw, case):
    id, block = next(fields(raw))
    if id != 20:
        return raw
    out = b""
    for k, v in fields(block):
        if k == 2 and case == "commit":
            out += msg(2, v) + msg(2, num(1, 3))
        elif k == 2 and case == "vote":
            for n, x in fields(v):
                if n == 2:
                    vote = dict(fields(x))
                    out += msg(
                        2,
                        msg(
                            2,
                            split_validator(vote[1], 1)
                            + num(3, vote.get(3, 0) + 2**32),
                        ),
                    )
        elif k == 3:
            e = dict(fields(v))
            out += msg(
                3,
                num(1, e.get(1, 0) + 2**32)
                + split_validator(e[2], 2)
                + num(3, e[3])
                + msg(4, e[4])
                + num(5, e.get(5, 0)),
            )
        elif k == 6:
            stamp = dict(fields(v))
            out += msg(
                6, num(2, 2**32 + stamp.get(2, 0)) + num(1, stamp[1]) + num(9, 3)
            )
        else:
            out += msg(k, v) if isinstance(v, bytes) else num(k, v)
    return msg(20, out)


def run(net):
    rows = history(net)
    for case in ("commit", "vote"):
        qs = [mutate(q, case) for q in rows]
        expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, qs)))]
        actual = execute(qs)
        diff = [
            i for i, (a, b) in enumerate(zip(expected, actual, strict=True)) if a != b
        ]
        print(net, case, len(qs), diff[:3])
        assert not diff


if __name__ == "__main__":
    for net in ("empty", "v9-empty", "evidence"):
        run(net)
