"""Receive a voucher whose denom has every kind of cased letter.

The bank store keeps the upper-case denom as the symbol. Go maps each
character to one character with the Unicode 15 tables of Go 1.26.
"""

import json

from protocol import msg
from proven_state import receive, run

BLOCKS = [
    (0x80, 0x590),
    (0x10A0, 0x1100),
    (0x13A0, 0x1400),
    (0x1C80, 0x1CC0),
    (0x1D79, 0x1D90),
    (0x1E00, 0x2000),
    (0x214E, 0x2190),
    (0x24B0, 0x24F0),
    (0x2C00, 0x2D30),
    (0xA640, 0xA800),
    (0xAB30, 0xABC0),
    (0xFB00, 0xFB18),
    (0xFF41, 0xFF5B),
    (0x10400, 0x105C0),
    (0x10CC0, 0x10D90),
    (0x118C0, 0x118E0),
    (0x16E60, 0x16EC0),
    (0x1E922, 0x1E944),
]


def build(a, b, claim):
    denom = "".join(chr(c) for first, end in BLOCKS for c in range(first, end))
    data = dict(denom=denom, amount="7", sender="s", receiver=a.decode())
    return [receive(claim, a, 1, json.dumps(data).encode())]


if __name__ == "__main__":
    query = msg(6, msg(2, b"/cosmos.bank.v1beta1.Query/DenomsMetadata"))
    run("voucher-symbols", build, queries=[query], gas=3400000)
