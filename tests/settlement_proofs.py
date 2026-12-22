"""Failed proofs must preserve both the commitment and the solo client sequence."""

from protocol import fields, msg, num
from signed_forwarding import run


def changed(raw):
    # A well-formed signature for a different document.
    p = dict(fields(raw))
    return msg(1, p[1]) + num(2, p[2] + 1)


def stale(raw):
    return msg(1, dict(fields(raw))[1]) + num(2, 1)


def check(net):
    for timeout, close, which in [
        (False, False, 1),
        (True, False, 1),
        (True, True, 1),
        (True, True, 2),
    ]:
        for alter, code in [
            (changed, 5),
            (stale, 6),
            (lambda _: num(2, 1), 6),
            (lambda _: b"x", 1),
            (lambda _: b"\x0a\x04x", 1),
        ]:

            def modify(seq, raw):
                return alter(raw) if seq == which else raw

            run(net, timeout, False, on_close=close, expected=code, alter=modify)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        check(net)
