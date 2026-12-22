"""Drive real Rust TimeoutTicker and Rattle using the same logical clock."""

from random import Random
from subprocess import check_output
from protocol import msg, num, frame, frames, fields
from commit_vectors import exe

SECOND = 10**9


def integer(k, x):
    return num(k, x % (1 << 64))


def pair(s, n):
    return integer(1, s) + integer(2, n)


def history(seed):
    rng = Random(seed)
    now = rng.choice([-1, 0, 1792000000 * SECOND])
    ops = []

    def emit(t, ti=b""):
        ops.append(msg(1, msg(1, pair(*divmod(t, SECOND))) + ti))

    def schedule(h, r, s, d):
        return msg(2, msg(1, d) + integer(2, h) + integer(3, r) + num(4, s))

    for h in range(1, 21):
        for bad in [
            pair(1, -1),
            pair(-1, 1),
            pair(0, SECOND),
            pair(9223372036, 854775808),
            pair(-9223372036, -854775809),
        ]:
            emit(now, schedule(h, 0, 1, bad))
        for r in range(2):
            for s in (1, 3, 5, 7):
                ns = rng.choice(
                    [
                        -(2**63),
                        -1,
                        0,
                        1,
                        SECOND - 1,
                        2**63 - 1,
                        rng.randint(0, SECOND * 10),
                    ]
                )
                sign = 1 if ns >= 0 else -1
                d = pair(sign * (abs(ns) // SECOND), sign * (abs(ns) % SECOND))
                ti = schedule(h, r, s, d)
                emit(now, ti)
                emit(now + 1, ti)
                emit(now, schedule(h - 1, r + 1, 8, d))
                emit(now, schedule(h, r - 1, 8, d))
                emit(now, schedule(h, r, 9, d))
                emit(now + ns - 1)
                if rng.randrange(3):
                    emit(now + ns)
                    emit(now, ti)
                    emit(now + ns + 1)
                now += rng.randrange(SECOND)
    return ops


def main():
    histories = [history(i) for i in range(12)]
    data = b"".join(frame(b"".join(h)) for h in histories)
    rust = check_output(["target/nodestore_oracle", "--ticker"], input=data)
    rt = check_output([exe, "consensus", "ticker"], input=data)
    for h, x, y in zip(histories, frames(rust), frames(rt), strict=True):
        for i, (a, b) in enumerate(zip(fields(x), fields(y), strict=True)):
            assert a == b, (i, h[i], a, b)
    assert rust == rt
    print(sum(map(len, histories)), "timeout operations matched")


if __name__ == "__main__":
    main()
