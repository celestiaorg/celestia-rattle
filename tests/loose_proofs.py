"""Proofs in encodings that only the decoder of gogoproto accepts."""

import json
import random

from ica_wire import unusual
from protocol import fields, msg, num
from proven_state import receive, run

COUNT = 48


def loosen(r, raw, depth):
    """Rewrite some of the nested messages of a proof."""
    parts = []
    for k, v in fields(raw):
        # The levels are proofs, proof, existence and leaf. Their first
        # nested message always has the lowest field number that is not text.
        if isinstance(v, bytes) and (depth < 2 or (depth == 2 and k == 3)):
            v = loosen(r, v, depth + 1)
        parts.append(msg(k, v) if isinstance(v, bytes) else num(k, v))
    raw = b"".join(parts)
    return unusual(r, raw) if r.random() < 0.3 else raw


def build(a, b, claim):
    r = random.Random(7)

    def loose(path, value):
        proof, height = claim(path, value)
        return loosen(r, proof, 0), height

    items = []
    for i in range(COUNT):
        data = dict(denom="stake", amount=str(i + 1), sender="s", receiver=a.decode())
        items.append(receive(loose, a, i + 1, json.dumps(data).encode()))
    return items


if __name__ == "__main__":
    run("loose-proofs", build)
