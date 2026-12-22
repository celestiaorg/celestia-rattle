"""Compare the Rattle pool and the linked celestia-rs CAT pool after each operation."""

import struct
import subprocess

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num
from signed_check import sign
from signed_redelegation import history
from signed_scenario import compare


def reap(size=-1, gas=-1):
    return bytes([2]) + struct.pack(">qq", size, gas)


def first(n):
    return bytes([6]) + struct.pack(">q", n)


def test(ops, cfg=()):
    raw = b"".join(map(frame, ops))
    args = list(map(str, cfg))

    def run(argv):
        return list(frames(subprocess.check_output(argv + args, input=raw)))

    rust = run(["target/mempool_oracle"])
    actual = run([exe, "mempool"])
    for i, (op, a, b) in enumerate(zip(ops, rust, actual, strict=True)):
        if a != b:
            pos = next((j for j, (x, y) in enumerate(zip(a, b)) if x != y), 0)
            raise AssertionError(
                (cfg, i, op[0], len(a), len(b), a[pos : pos + 70], b[pos : pos + 70])
            )
    print("pool", cfg, len(ops), "exact replies", flush=True)
    return actual


def signed(net):
    source = history(net)
    chain = dict(fields(next(fields(source[0]))[1]))[2]
    txs = []

    def scenario(a, b, keys, tx, legacy):
        for i in range(10):
            who = i % 2
            txs.append(
                sign(
                    keys[who],
                    (a, b)[who],
                    seq=i // 2,
                    chain=chain,
                    account=2 + who,
                    gas=180000 + 5000 * i,
                    fee_amount=[
                        1000,
                        2000,
                        5000,
                        2000,
                        3500,
                        2000,
                        1400,
                        1100,
                        5000,
                        1000,
                    ][i],
                    memo=b"m" * i,
                )
            )
        return [[], [txs[0]], [], [], [], [], []], [0], lambda h: []

    records = compare(net, scenario)
    pre = [bytes([0]) + q for q, _, _ in records]
    ops = pre[:3]
    for t in txs:
        ops.extend([bytes([1]) + t, first(-1)])
    for t in [txs[0], txs[3], txs[1][:-1] + bytes([txs[1][-1] ^ 1]), b"bad"]:
        ops.extend([bytes([1]) + t, bytes([5]) + t])
    ops.extend(first(i) for i in range(12))
    for size in (
        -1,
        0,
        1,
        len(txs[0]) - 1,
        len(txs[0]),
        450,
        720,
        1000,
        1700,
        2400,
        5000,
    ):
        for gas in (-1, 0, 180000, 300000, 600000, 1400000, 3000000):
            ops.append(reap(size, gas))
    timestamp = dict(fields(next(fields(source[3]))[1]))[6]
    proposals = len(ops)
    for maximum in [0, 1, 300, 340, 500, 680, 720, 980, 2000, 5000]:
        template = num(1, maximum) + num(5, 2) + msg(6, timestamp)
        ops.append(bytes([8]) + struct.pack(">qq", -1, -1) + template)
    for tx in txs[:2]:
        for extra in range(-1, 5):
            template = num(1, len(tx) + extra) + num(5, 2) + msg(6, timestamp)
            ops.append(bytes([0]) + msg(16, template + msg(2, tx)))

    def inspect():
        ops.extend([bytes([7]), reap(), *[bytes([5]) + t for t in txs]])

    inspect()
    for i in range(3, len(pre), 2):
        ops.extend(pre[i : i + 2])
        inspect()
    ops.extend([bytes([3]) + txs[1], bytes([3]) + txs[7]])
    inspect()
    ops.append(bytes([4]))
    inspect()
    for cfg in (
        (),
        (700, 1000, 2, 100, 5),
        (5000, 1000, 2, 2, 10),
        (5000, 100, 1, 100, 2),
        (5000, 1000, 1, 100, 100),
    ):
        replies = test(ops, cfg)
        if not cfg:
            for reply in replies[3:23:2]:
                tag, body = next(fields(reply))
                assert tag == 9 and not dict(fields(body)).get(1), reply[:160]
            assert len(list(frames(replies[22]))) == len(txs)
            assert next(fields(replies[23]))[0] == 1
            n = 0
            for i, r in enumerate(replies[proposals : proposals + 10]):
                tag, b = next(fields(r))
                assert tag == 17
                count = sum(t == 1 for t, _ in fields(b))
                if i == 0:
                    assert count == 10
                n += count
            assert n >= 20
            assert replies[-12] == bytes(7) + bytes([7]) + bytes(16)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        signed(net)
