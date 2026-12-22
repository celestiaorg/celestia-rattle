"""Compare every peer transition and eligible outgoing vote bitmap with Rust."""

from random import Random
from subprocess import check_output
from commit_vectors import exe
from protocol import fields, frame, frames, msg, num


def history(n):
    rng = Random(n)

    def bits(size):
        return num(1, size) + b"".join(
            num(2, rng.getrandbits(64)) for _ in range((size + 63) // 64)
        )

    ops = []

    def add(op, h, r, t=2, index=0, other=-1, commit=False):
        values = [op, h, r, t, n, index, other, int(commit)]
        raw = b"".join(num(k, v % (1 << 64)) for k, v in enumerate(values, 1))
        raw += msg(9, bits(n))
        if rng.randrange(2):
            raw += msg(10, bits(rng.choice([0, n, n, 1, 65])))
        raw += (
            msg(11, rng.randbytes(32))
            + num(12, rng.randrange(200))
            + num(13, 1800000000 + len(ops))
        )
        ops.append(msg(1, raw))

    for h in range(1, 12):
        add(1, h, 0, 1, other=2)
        add(2, h - 1, 2)
        add(9, h - 1, 2, index=n - 1)
        add(8, h - 1, 2, index=0)
        add(11, h, 2, commit=True)
        add(9, h, 2, index=n - 1)
        for r in range(3):
            add(1, h, r, 3)
            add(3, h, r, other=r - 1)
            add(2, h, r)
            add(7, h, r - 1)
            add(5, h, r, index=n - 1)
            for _ in range(45):
                add(
                    rng.randint(1, 13),
                    rng.choice([h, h, h, h - 1, h + 1]),
                    rng.choice([r, r, r - 1, r + 1]),
                    rng.choice([1, 1, 2, 2, 3]),
                    rng.randint(-1, n),
                    r - 1,
                    rng.choice([True, False]),
                )
            add(1, h, r, 6)
            add(9, h, r, index=0)
    return ops


def main():
    histories = [history(n) for n in [1, 4, 63, 64, 65, 130]]
    raw = b"".join(frame(b"".join(h)) for h in histories)
    want = check_output(["target/nodestore_oracle", "--peer-state"], input=raw)
    got = check_output([exe, "consensus", "peer-state"], input=raw)
    for h, a, b in zip(histories, frames(want), frames(got), strict=True):
        for i, (x, y) in enumerate(zip(fields(a), fields(b), strict=True)):
            assert x == y, (i, h[i], list(fields(x[1])), list(fields(y[1])))
    assert want == got
    print(sum(map(len, histories)), "peer state transitions matched")


if __name__ == "__main__":
    main()
