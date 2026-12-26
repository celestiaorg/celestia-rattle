"""Singular protobuf fields that occur more than once in a transaction.

Go merges the parts of a message and keeps the last of any other value. The
signature covers the bytes as sent.
"""

import json

from protocol import fields, msg, num
from signed_check import address, public
from signed_redelegation import history
from signed_scenario import compare
from signer_keys import DIRECT, URL, configure, KEYS, sign_parts, signature

SEND = b"/cosmos.bank.v1beta1.MsgSend"
DELEGATE = b"/cosmos.staking.v1beta1.MsgDelegate"
utia = msg(1, b"utia")


def scenario(a, b, keys, tx, old):
    def one(i, body=None, fee=None, info=None, order=False):
        key, me = KEYS[i], address(KEYS[i])
        any_key = msg(1, msg(1, URL) + msg(2, msg(1, public(key))))
        send = msg(1, me) + msg(2, a) + msg(3, utia + msg(2, b"5"))
        body = body(me, send) if body else msg(1, msg(1, SEND) + msg(2, send))
        fee = fee or msg(2, msg(1, utia + msg(2, b"10000")) + num(2, 200000))
        info = msg(1, info(any_key) if info else any_key + DIRECT)
        return sign_parts(key, 4 + i, body, fee + info if order else info + fee, CHAIN)

    def legacy():
        """Legacy JSON covers decoded values, so the memo is the last one."""
        key, me = KEYS[0], address(KEYS[0]).decode()
        coins = lambda n: [{"amount": str(n), "denom": "utia"}]
        doc = {
            "account_number": "4",
            "chain_id": CHAIN.decode(),
            "fee": {"amount": coins(10000), "gas": "200000"},
            "memo": "memo",
            "msgs": [
                {
                    "type": "cosmos-sdk/MsgSend",
                    "value": {
                        "amount": coins(5),
                        "from_address": me,
                        "to_address": a.decode(),
                    },
                }
            ],
            "sequence": "1",
            "timeout_height": "50",
        }
        send = msg(1, me.encode()) + msg(2, a) + msg(3, utia + msg(2, b"5"))
        body = msg(2, b"x") + any_send(send) + msg(2, b"memo") + num(3, 9) + num(3, 50)
        fee = msg(2, msg(1, utia + msg(2, b"10000")) + num(2, 200000))
        info = msg(1, msg(1, URL) + msg(2, msg(1, public(key))))
        info = msg(1, info + msg(2, msg(1, num(1, 127))) + num(3, 1))
        text = json.dumps(doc, separators=(",", ":"), sort_keys=True).encode()
        return msg(1, body) + msg(2, info + fee) + msg(3, signature(key, text))

    amount = lambda n: msg(2, str(n).encode())
    any_send = lambda v: msg(1, msg(1, SEND) + msg(2, v))
    delegate = lambda me, coin: msg(
        1, msg(1, DELEGATE) + msg(2, msg(1, me) + msg(2, VALIDATOR) + coin)
    )
    price = msg(1, utia + msg(2, b"10000"))
    txs = [
        # The amount of a delegation in two parts, and with repeated values.
        one(0, lambda me, send: delegate(me, msg(3, utia) + msg(3, amount(7)))),
        one(
            1,
            lambda me, send: delegate(me, msg(3, utia + amount(3)) + msg(3, amount(9))),
        ),
        one(2, lambda me, send: any_send(msg(1, b) + msg(2, b) + send)),
        # A repeated coin is a list, which must not hold the same name twice.
        one(3, lambda me, send: any_send(send + msg(3, utia + amount(1)))),
        one(
            4,
            lambda me, send: msg(2, b"x" * 300)
            + any_send(send)
            + msg(2, b"memo")
            + num(3, 1)
            + num(3, 0),
        ),
        one(5, lambda me, send: msg(1, msg(2, send) + msg(1, b"/x") + msg(1, SEND))),
        # The fee and the signer in parts.
        one(6, fee=msg(2, num(2, 200000)) + msg(2, price)),
        one(7, fee=msg(2, num(2, 1) + price) + msg(2, num(2, 200000)), order=True),
        one(8, info=lambda k: k + msg(2, b"") + DIRECT + num(3, 4) + num(3, 0)),
        one(9, info=lambda k: k + msg(2, msg(1, num(1, 127))) + DIRECT),
        one(10, info=lambda k: k + DIRECT + msg(2, msg(1, num(1, 127)))),
        one(11, info=lambda k: k + DIRECT + msg(2, msg(1, b""))),
        legacy(),
    ]
    return [txs], [], lambda h: []


if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        first = dict(fields(next(fields(history(net)[0]))[1]))
        CHAIN = first[2]
        gentx = json.loads(first[5])["genutil"]["gen_txs"][0]
        VALIDATOR = gentx["body"]["messages"][0]["validator_address"].encode()
        compare(net, scenario, configure, recorded="split-fields", version=version)
