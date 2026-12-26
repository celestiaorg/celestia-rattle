"""Staking messages accept any integer below 2^256 and any decimal below 2^315."""

from empty_validator import create, stake
from protocol import msg, num
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg
from upper_addresses import STAKE, rich
import upper_addresses

HUGE = [2**127, 2**128, 2**197, 2**255, 2**256 - 1, 2**256, -1, -(2**200)]
RATES = [2**127, 2**128, 2**255, 2**315 - 1, 2**316, -(2**130)]


def amount(n):
    return msg(1, b"utia") + msg(2, b"%d" % n)


def scenario(a, b, keys, tx, legacy):
    main = upper_addresses.VALIDATOR
    pair = msg(1, a) + msg(2, main)
    # The unbonding entry of the first block has height 1.
    first = [stake(b"Delegate", a, main, 500000), stake(b"Undelegate", a, main, 900)]
    items = []
    for n in HUGE:
        coin = amount(n)
        cancel = pair + msg(3, coin) + num(4, 1)
        items += [
            any_msg(STAKE + b"Undelegate", pair + msg(3, coin)),
            any_msg(
                STAKE + b"BeginRedelegate", pair + msg(3, operator(b)) + msg(4, coin)
            ),
            any_msg(STAKE + b"CancelUnbondingDelegation", cancel),
        ]
    other = [create(operator(b))]
    refused = []
    for n in RATES:
        text = b"%d" % n
        for rates in ((text, 10, 1), (6, text, 1), (6, 10, text), (text, text, text)):
            refused.append(create(operator(a), rates))
        edit = msg(1, msg(1, b"q")) + msg(2, operator(b))
        refused.append(any_msg(STAKE + b"EditValidator", edit + msg(3, text)))
    for n in HUGE:
        text = b"%d" % n
        refused.append(create(operator(a), minimum=text))
        edit = msg(1, msg(1, b"q")) + msg(2, operator(b))
        refused.append(any_msg(STAKE + b"EditValidator", edit + msg(4, text)))
    # A transaction that cannot be decoded does not use a sequence number.
    seqs = [1, 1]
    blocks = [[tx(0, 0, *first, gas=900000), tx(1, 0, *other)]]

    def add(who, m, n):
        out = tx(who, seqs[who], m)
        if b"%d" % 2**256 not in m and b"%d" % 2**316 not in m:
            seqs[who] += 1
        return out

    blocks.append([add(0, m, 0) for m in items])
    who = lambda m: 0 if b"MsgCreate" in m else 1
    blocks.append([add(who(m), m, 0) for m in refused])
    return blocks, None, lambda h: []


if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        compare(net, scenario, rich, recorded="large-stakes", version=version)
