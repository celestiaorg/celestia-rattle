"""Voted decimals can exceed 128 bits, and can use any Go number notation."""

from protocol import msg, num
from signed_spend import any_msg, coin
from voted import GOV, run

ONE = 10**18
MINFEE = b"/celestia.minfee.v1.MsgUpdateMinfeeParams"
DIST = b"/cosmos.distribution.v1beta1.MsgUpdateParams"
SLASH = b"/cosmos.slashing.v1beta1.MsgUpdateParams"
STAKE = b"/cosmos.staking.v1beta1.MsgUpdateParams"


def change(url, params):
    return [any_msg(url, msg(1, GOV) + msg(2, params))]


def price(text):
    return change(MINFEE, msg(1, text))


def tax(text, base=b"0", bonus=b"0"):
    return change(DIST, msg(1, text) + msg(2, base) + msg(3, bonus) + num(4, 1))


def slash(signed=b"0", double=b"%d" % (ONE // 50), down=b"0"):
    p = num(1, 10000) + msg(2, signed) + msg(3, num(1, 60)) + msg(4, double)
    return change(SLASH, p + msg(5, down))


def rate(text):
    p = msg(1, num(1, 337 * 3600)) + num(2, 100) + num(3, 7) + num(4, 10000)
    return change(STAKE, p + msg(5, b"utia") + msg(6, text))


def build(last):
    def proposals(a, b, validator, version):
        numbers = [2**127, 2**130, 2**255, 2**315 - 1, -(2**130), -1]
        out = [f(b"%d" % n) for n in numbers for f in (tax, rate)]
        for n in (b"%d" % 2**130, b"-%d" % 2**130, b"0x2386f26fc10000", b"010", b"1_0"):
            out += [
                slash(n),
                slash(double=n),
                slash(down=n),
                tax(b"0", n),
                tax(n),
                rate(n),
            ]
        out += [price(p) for p in (b"-5", b"0x10", b"%d" % 2**255, last)]
        return out

    return proposals


def pay(gas):
    def extra(a, b, validator, tx):
        send = msg(1, b) + msg(2, a) + msg(3, coin(5))
        send = any_msg(b"/cosmos.bank.v1beta1.MsgSend", send)
        # Early transactions pay a normal price, and later ones the new price.
        return [[tx(1, i, send, gas=g)] for i, g in enumerate([100000] + [gas] * 3)]

    return extra


if __name__ == "__main__":
    names = [b"minfee.v1.Query/NetworkMinGasPrice"]
    queries = [msg(6, msg(2, b"/celestia." + n)) for n in names]
    queries.append(msg(6, msg(2, b"/cosmos.slashing.v1beta1.Query/Params")))
    queries.append(msg(6, msg(2, b"/cosmos.distribution.v1beta1.Query/Params")))
    run("large-params", build(b"%d" % 2**140), queries=queries, extra=pay(200000))
    # The product with the gas limit does not fit in a decimal.
    largest = build(b"%d" % (2**315 - 1))
    run("largest-price", largest, queries=queries, extra=pay(200000))
