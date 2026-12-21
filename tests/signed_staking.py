"""Compare signed delegation and unstaking gas boundaries with the SDK."""
import subprocess
from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, frame, frames, msg, num
from signed_check import TARGET, address, execute, sign
from signed_rewards import genesis, operator
from test_bank import block, balance, query
from test_downtime import ADDR


def check(key, sender, op, messages, gas, failure):
    tx = sign(key, sender, messages=messages, gas=gas)
    vote = msg(1, msg(1, ADDR) + num(3, 5)) + num(3, 2)
    body = dict(fields(block(2, tx)))[20] + msg(2, msg(2, vote))
    items = [genesis(sender, op), block(1), msg(11), msg(20, body), msg(11)]
    raw = b"".join(map(frame, items))
    cmd = [TARGET / "bank_oracle", "--signed", "--gas"]
    roots = subprocess.check_output(cmd, input=raw)
    replies = execute(items + [query(sender)])
    actual = dict(fields(replies[3][1]))[2]
    assert roots == b"".join(dict(fields(v))[5] for k, v in replies if k == 21), (gas, failure)
    if failure:
        assert dict(fields(actual))[1] == 11
        assert balance(replies[-1][1]) == 10**12 - 800
    else:
        expected = next(frames(subprocess.check_output(cmd + ["--events"], input=raw)))
        assert actual == expected, (dict(fields(actual)).get(6), dict(fields(expected)).get(6))
        return dict(fields(actual))[6]


if __name__ == "__main__":
    key = ec.generate_private_key(ec.SECP256K1())
    sender = address(key)
    op = operator(sender)

    def stake(method, n):
        coin = msg(1, b"utia") + msg(2, str(n).encode())
        return msg(1, b"/cosmos.staking.v1beta1.Msg" + method) + msg(2, msg(1, sender) + msg(2, op) + msg(3, coin))

    delegate = stake(b"Delegate", 500000)
    withdraw = stake(b"Undelegate", 100000)
    for messages in [[delegate], [withdraw], [delegate, withdraw], [withdraw, withdraw]]:
        limit = check(key, sender, op, messages, 500000, False)
        assert check(key, sender, op, messages, limit, False) == limit
        check(key, sender, op, messages, limit - 1, True)
    print("Matched twelve signed staking transactions across gas limits")
