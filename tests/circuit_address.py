"""Circuit breaker grants to malformed addresses.

Go reports the wrong prefix of an address with a code of its own, 35.
"""

from circuit_gas import PREFIX, SEND, configure
from protocol import msg, num
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg


def scenario(a, b, keys, tx, legacy):
    allow = msg(3, num(1, 1) + msg(2, SEND))
    grants = [
        any_msg(PREFIX + b"AuthorizeCircuitBreaker", msg(1, a) + msg(2, who) + allow)
        for who in (b"", b"bad", operator(b), b)
    ]
    return [[tx(0, i, item)] for i, item in enumerate(grants)], None, lambda h: []


if __name__ == "__main__":
    for v in (9, 10, 11):
        net = "v9-empty" if v == 9 else "empty"
        compare(net, scenario, configure, recorded="circuit-address", version=v)
