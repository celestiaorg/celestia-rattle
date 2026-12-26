"""Run messages in transactions of accounts that have not signed before.

The fixtures come from Go celestia-app (see go_vectors.py).
"""

import json

import go_vectors
import message_fuzz
from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, msg
from signed_check import address, sign
from signed_redelegation import history
from signed_spend import any_msg, coin

BASE = 1000


def key(i):
    return ec.derive_private_key(BASE + i, ec.SECP256K1())


def spend(user, other):
    body = msg(1, user) + msg(2, other) + msg(3, coin(1))
    return any_msg(b"/cosmos.bank.v1beta1.MsgSend", body)


def requests(version, blocks, edit=None, empty=1):
    """Build the ABCI requests of blocks of (build, options) pairs.

    The function build gets the signer and another account and returns one
    message or a list. The option who names the signer to use again; the other
    options go to signed_check.sign.
    """
    count = sum(map(len, blocks))
    first = message_fuzz.scenario(1, version, count, "MsgSend$")[0][0]
    if edit:
        init = [*fields(next(fields(first))[1])]
        g = json.loads(dict(init)[5])
        edit(g)
        init = [(k, json.dumps(g).encode() if k == 5 else v) for k, v in init]
        first = msg(5, go_vectors.join(init))
    records = history("v9-empty" if version == 9 else "empty")
    chain = dict(fields(next(fields(first))[1]))[2]
    other = address(key(0))
    number = 1
    used = {}
    made = [[]]
    for block in blocks:
        made.append([])
        for build, options in block:
            number += 1
            who = options.get("who", number)
            seq = used.get(who, 0)
            used[who] = seq + 1
            user = address(key(who))
            items = build(user, other)
            usual = dict(gas=3000000, fee_amount=20000, seq=seq, account=2 + who)
            usual |= {k: v for k, v in options.items() if k != "who"}
            items = items if isinstance(items, list) else [items]
            made[-1].append(sign(key(who), user, chain=chain, messages=items, **usual))
    out = [first]
    for h, txs in enumerate(made + [[]] * empty):
        header = next(fields(records[2 * h + 1]))[1]
        out += [msg(20, b"".join(msg(1, t) for t in txs) + header), msg(11)]
    return out


def run(name, blocks, versions=(9, 10, 11), logs=True, **options):
    return [
        go_vectors.check(name, v, requests(v, blocks, **options), logs)
        for v in versions
    ]
