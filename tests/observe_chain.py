"""Turn generated block test data into independent consensus inputs."""

from subprocess import check_output, run
from commit_vectors import exe
from protocol import fields, frame, frames, msg, num


def trace(record, sign, activate):
    row = dict(fields(next(frames(record))))
    block = row[1]
    h = dict(fields(dict(fields(block))[1]))
    height = h[3]
    commit = dict(fields(row[3]))
    bid = commit[3]
    sig = dict(fields(commit[4]))
    pos = b"\x11" + height.to_bytes(8, "little")
    chain = h[2]
    stamp = sig[3]
    common = num(2, height)
    body = num(4, 2**64 - 1) + msg(5, bid) + msg(6, stamp)
    doc = num(1, 32) + pos + body + msg(7, chain)
    prop = num(1, 32) + common + body + msg(7, sign(frame(doc)))
    events = [num(1, 10**9), msg(4, prop)]
    parts = next(
        frames(
            check_output(
                [exe, "consensus", "parts"], input=frame(num(1, 65536) + msg(2, block))
            )
        )
    )
    part = msg(5, dict(fields(parts))[2]) + num(6, height)
    if height % 2:
        events.append(part)
    for k in [1, 2]:
        body = msg(4, bid) + msg(5, stamp)
        doc = num(1, k) + pos + body + msg(6, chain)
        signature = sig[4] if k == 2 else sign(frame(doc))
        vote = num(1, k) + common + body + msg(6, sig[2]) + msg(8, signature)
        if k == 2 and activate and height >= activate:
            ext = b"extension" if height % 2 else b""
            doc = (msg(1, ext) if ext else b"") + pos + msg(4, chain)
            vote += msg(9, ext) + msg(10, sign(frame(doc)))
        events.append(msg(2, vote))
    if height % 2 == 0:
        events.append(part)
    return frame(num(3, dict(fields(stamp))[1]) + b"".join(msg(8, e) for e in events))


def compare(init, traces, expected):
    raw = frame(init) + b"".join(traces)
    actual = check_output([exe, "observe-chain"], input=raw)
    assert actual == expected
    for i in (0, 1):
        events = list(fields(next(frames(traces[i]))))
        for tag in (2, 5):
            # Drop the deciding precommit or the only part.
            idx = max(
                j
                for j, (k, v) in enumerate(events)
                if k == 8 and tag in dict(fields(v))
            )
            bad = b"".join(
                (msg if k == 8 else num)(k, v)
                for j, (k, v) in enumerate(events)
                if j != idx
            )
            result = run(
                [exe, "observe-chain"],
                input=frame(init) + b"".join(traces[:i]) + frame(bad),
                capture_output=True,
            )
            assert (
                result.returncode == 2
                and not result.stdout
                and b"no complete block decision" in result.stderr
            ), result.stderr
