"""A validator without stake accepts delegations until it is removed."""

from protocol import msg, num
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg, coin
from upper_addresses import DIST, STAKE, rich
import upper_addresses

FULL = 200 * 10**6


def create(op, rates=(6, 10, 1), minimum=b"1", value=b"%d" % FULL, seed=0):
    key = msg(1, bytes(range(seed, seed + 32)))
    rates = b"".join(
        msg(i, n if isinstance(n, bytes) else b"%d" % (n * 10**16))
        for i, n in enumerate(rates, 1)
    )
    body = msg(1, msg(1, b"n")) + msg(2, rates) + msg(3, minimum) + msg(5, op)
    body += msg(6, any_msg(b"/cosmos.crypto.ed25519.PubKey", key))
    return any_msg(
        STAKE + b"CreateValidator", body + msg(7, msg(1, b"utia") + msg(2, value))
    )


def stake(kind, who, op, n):
    return any_msg(STAKE + kind, msg(1, who) + msg(2, op) + msg(3, coin(n)))


def move(who, src, dst, n):
    body = msg(1, who) + msg(2, src) + msg(3, dst) + msg(4, coin(n))
    return any_msg(STAKE + b"BeginRedelegate", body)


def claim(who, op):
    return any_msg(DIST + b"WithdrawDelegatorReward", msg(1, who) + msg(2, op))


def scenario(a, b, keys, tx, legacy):
    op, main = operator(a), upper_addresses.VALIDATOR
    seqs = [0, 0]

    def send(who, *items):
        seqs[who] += 1
        return tx(who, seqs[who] - 1, *items, gas=900000)

    pool = msg(1, b) + msg(2, op) + msg(3, coin(5000))
    commission = any_msg(DIST + b"WithdrawValidatorCommission", msg(1, op))
    blocks = [
        [send(0, create(op)), send(1, stake(b"Delegate", b, main, 5000))],
        [],
        # The same block empties the validator and fills it again.
        [
            send(0, any_msg(DIST + b"DepositValidatorRewardsPool", pool.replace(b, a))),
            send(0, stake(b"Undelegate", a, op, FULL)),
            send(1, stake(b"Delegate", b, op, 700)),
            send(1, stake(b"Undelegate", b, op, 700)),
        ],
        # A later block finds the empty validator without power.
        [
            send(1, claim(b, op)),
            send(1, stake(b"Undelegate", b, op, 1)),
            send(1, any_msg(DIST + b"DepositValidatorRewardsPool", pool)),
            send(1, move(b, main, op, 900)),
            send(1, claim(b, op)),
        ],
        [
            send(1, move(b, op, main, 900)),
            send(1, stake(b"Undelegate", b, op, 900)),
            send(0, stake(b"Delegate", a, op, FULL)),
        ],
        [
            send(0, commission),
            send(0, claim(a, op)),
            send(1, stake(b"Delegate", b, op, 1)),
        ],
        [],
    ]
    return blocks, None, lambda h: []


if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        compare(net, scenario, rich, recorded="empty-validator", version=version)
