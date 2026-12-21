"""Exercise escrow gas limits against the live Rust signed transaction router."""
import json
import subprocess
from cryptography.hazmat.primitives.asymmetric import ec

from protocol import fields, frame, frames, msg, num
from signed_check import TARGET, address, execute, sign, start
from test_bank import balance, block, query
from test_fibre import init


def genesis(sender):
    data = dict(fields(dict(fields(start(sender)))[5]))
    app = json.loads(data[5])
    fibre = json.loads(dict(fields(dict(fields(init()))[5]))[5])["fibre"]
    fibre["params"]["withdrawal_delay"] = "60s"
    app["fibre"] = fibre
    return msg(5, msg(1, data[1]) + msg(2, data[2]) + msg(5, json.dumps(app).encode()) + num(6, 1))


def check(key, sender, messages, gas, failure):
    tx = sign(key, sender, messages=messages, gas=gas)
    items = [genesis(sender), block(1, tx), msg(11)]
    raw = b"".join(map(frame, items))
    cmd = [TARGET / "bank_oracle", "--signed", "--gas"]
    root = subprocess.check_output(cmd, input=raw)
    replies = execute(items + [query(sender)])
    final = dict(fields(replies[1][1]))
    actual = final[2]
    assert root == final[5], (gas, dict(fields(actual)).get(3))
    if failure:
        assert dict(fields(actual))[1] == 11
        assert balance(replies[-1][1]) == 10**12 - 800
    else:
        expected = next(frames(subprocess.check_output(cmd + ["--events"], input=raw)))
        assert actual == expected, (dict(fields(actual)).get(6), dict(fields(expected)).get(6))
        return dict(fields(expected))[6]


if __name__ == "__main__":
    key = ec.generate_private_key(ec.SECP256K1())
    sender = address(key)

    def escrow(method, amount):
        coin = msg(1, b"utia") + msg(2, str(amount).encode())
        return msg(1, b"/celestia.fibre.v1.Msg" + method) + msg(2, msg(1, sender) + msg(2, coin))

    deposit = escrow(b"DepositToEscrow", 100000)
    withdraw = escrow(b"RequestWithdrawal", 99999)
    for messages in [[deposit], [deposit, deposit], [deposit, withdraw]]:
        limit = check(key, sender, messages, 200000, False)
        assert check(key, sender, messages, limit, False) == limit
        check(key, sender, messages, limit - 1, True)
    print("Matched nine signed Fibre commitments across gas limits")
