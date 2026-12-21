"""Validator commission transitions against the Rust staking keeper."""
import subprocess
from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, frame, frames, msg, num
from signed_check import TARGET, address, execute, sign
from signed_rewards import genesis, operator
from test_bank import block
from test_downtime import ADDR


def check():
    key = ec.generate_private_key(ec.SECP256K1())
    sender = address(key)
    op = operator(sender)
    items = [genesis(sender, op), block(1), msg(11)]
    cases = [(86399, 110, 12), (86400, 111, 15), (86400, 210, 11),
             (86400, 610, 18), (86400, 49, 18), (86400, 110, 0),
             (172799, 50, 12), (172800, 50, 0)]
    for h, (time, rate, _) in enumerate(cases, 2):
        edit = msg(1, msg(1, b"new name")) + msg(2, op) + msg(3, str(rate * 10**15).encode())
        any_msg = msg(1, b"/cosmos.staking.v1beta1.MsgEditValidator") + msg(2, edit)
        tx = sign(key, sender, seq=5+h, messages=[any_msg])
        vote = msg(1, msg(1, ADDR) + num(3, 5)) + num(3, 2)
        body = msg(1, tx) + msg(2, msg(2, vote)) + num(5, h) + msg(6, num(1, time))
        items.extend([msg(20, body), msg(11)])
    raw = b"".join(map(frame, items))
    cmd = [TARGET / "bank_oracle", "--signed", "--gas"]
    rust = subprocess.check_output(cmd, input=raw)
    expected = frames(subprocess.check_output(cmd + ["--events", "--full-result"], input=raw))
    replies = execute(items)
    roots = [dict(fields(v))[5] for k, v in replies if k == 21]
    results = [r for k, v in replies if k == 21 for tag, r in fields(v) if tag == 2]
    for i, (case, actual, ref) in enumerate(zip(cases, results, expected, strict=True)):
        got = dict(fields(actual))
        assert got.get(1, 0) == case[2], (case, got.get(3))
        assert got[6] == dict(fields(ref))[6], (case, got[6], dict(fields(ref))[6])
        assert actual == ref, (case, got.get(3), dict(fields(ref)).get(3))
        assert roots[i+1] == rust[32*(i+1):32*(i+2)], case
    print("Matched commission update roots and gas across", len(cases), "edits")


if __name__ == "__main__":
    check()
