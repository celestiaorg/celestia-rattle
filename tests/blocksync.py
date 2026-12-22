"""Blocksync channel envelopes and allocation limits against celestia-rs."""

from subprocess import check_output

from commit_vectors import corpus, exe
from protocol import frame, frames, msg, num


def sync(block, ext=None):
    return msg(3, msg(1, block) + (msg(2, ext) if ext is not None else b""))


def cases():
    yield b""
    yield msg(4)
    yield msg(6)
    yield msg(1, b"\x80")
    yield msg(1, msg(1, b"abc"))
    yield msg(3, b"\x80")
    numbers = [0, 1, 2, 255, 1 << 31, (1 << 63) - 1, 1 << 63, (1 << 64) - 1]
    for h in numbers:
        for tag in (1, 2):
            yield msg(tag, num(1, h))
        for base in numbers:
            yield msg(5, num(1, h) + num(2, base))
    for n in (9999, 10000, 10001):
        votes = msg(4) * n
        yield sync(msg(4, votes))
        yield sync(b"", votes)
        for attack in (
            msg(3) * n,
            msg(1, msg(1, msg(2, votes))),
            msg(1, msg(2, msg(1) * n)),
        ):
            yield sync(msg(3, msg(1, msg(2, attack))))
    # 100 entries, each charging the evidence record and 9999 validators.
    group = msg(1, msg(2, msg(3) * 9999)) * 100
    yield sync(msg(3, group))
    yield sync(msg(3, group + msg(1)))
    for name in ("empty", "blob"):
        for obj in corpus("ctypes/real-blocks-" + name)["blocks"]:
            yield sync(bytes.fromhex(obj["block"]))


if __name__ == "__main__":
    items = list(cases())
    data = b"".join(map(frame, items))
    expected = check_output(["target/nodestore_oracle", "--sync-check"], input=data)
    actual = check_output([exe, "sync-check"], input=data)
    for i, (a, b) in enumerate(zip(frames(actual), frames(expected), strict=True)):
        assert a == b, (i, a, b, items[i][:30])
    print(len(items), "blocksync envelopes and count boundaries matched")
