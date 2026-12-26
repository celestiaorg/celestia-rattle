"""Submit chain IDs whose revision does not fit in 64 bits.

ibc-go panics while it parses such a chain ID. The panic has its own code,
and before the ante handler it also has its own gas figure.
"""

from hashlib import sha256

from client_headers import CLIENT, PREFIX, replace, samples
from protocol import fields, msg, num
from signed_client_errors import TM
from signed_scenario import compare
from signed_spend import any_msg

IDS = [
    b"a-18446744073709551615",
    b"a-18446744073709551616",
    b"a-99999999999999999999999",
    b"a--99999999999999999999",
    b"a-09999999999999999999999",
    b"-99999999999999999999",
    b"\xff-99999999999999999999",
    b"\xff-7",
    b"\n-99999999999999999999",
    b"a\nb-99999999999999999999",
]


def root(leaves):
    if len(leaves) == 1:
        return sha256(b"\0" + leaves[0]).digest()
    split = 1
    while split * 2 < len(leaves):
        split *= 2
    return sha256(b"\1" + root(leaves[:split]) + root(leaves[split:])).digest()


def header(chain):
    """Rename the chain in a valid header and in its commit."""
    body = dict(fields(next(dict(fields(x))[2] for x in samples()[6:7])))
    signed = dict(fields(body[1]))
    h = replace(signed[1], 2, msg(2, chain))
    d = dict(fields(h))
    wrap = lambda x: x and msg(1, x)
    leaves = [d[1], wrap(chain), num(1, d[3]), d[4], d[5]]
    leaves += [wrap(d.get(i, b"")) for i in range(6, 15)]
    ident = dict(fields(dict(fields(signed[2]))[3]))
    commit = replace(signed[2], 3, msg(3, msg(1, root(leaves)) + msg(2, ident[2])))
    raw = msg(1, msg(1, h) + msg(2, commit)) + msg(2, body[2])
    return any_msg(PREFIX + b"Header", raw + msg(3, num(2, 1)) + msg(4, body[4]))


def scenario(a, b, keys, tx, legacy):
    def create(chain, revision=0, period=10):
        state = msg(1, chain) + msg(2, num(1, 1) + num(2, 3)) + msg(3, num(1, 5))
        state += msg(4, num(1, period)) + msg(5, num(1, 2)) + msg(6)
        state += msg(7, num(1, revision) + num(2, 1)) + msg(8, b"")
        cons = msg(1, num(1, 10**6)) + msg(2, msg(1, b"root")) + msg(3, bytes(32))
        body = msg(1, any_msg(TM + b"ClientState", state))
        body += msg(2, any_msg(TM + b"ConsensusState", cons)) + msg(3, a)
        return any_msg(b"/ibc.core.client.v1.MsgCreateClient", body)

    def update(chain):
        body = msg(1, CLIENT) + msg(2, header(chain)) + msg(3, a)
        return any_msg(b"/ibc.core.client.v1.MsgUpdateClient", body)

    items = [create(c) for c in IDS]
    items += [create(IDS[0], 2**64 - 1), create(b"\xff-7", 7), create(b"\xff")]
    items += [create(IDS[1], period=0), create(b"\xc2\xa0 ")]
    items += [update(c) for c in IDS]
    txs = [tx(0, i, item) for i, item in enumerate(items)]
    return [txs], None, lambda h: [msg(8, msg(1, t)) for t in txs]


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        compare(net, scenario, recorded="chain-revisions", version=version, logs=False)
