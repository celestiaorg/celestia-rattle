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
    wire = frame(init) + b"".join(packet_trace(i, t) for i, t in enumerate(traces, 1))
    assert check_output([exe, "observe-chain"], input=wire) == expected
    from packets import packet

    orphan = msg(8, msg(3, b"ignored") + msg(9, packet(33, b"x", False)))
    partial = frame(init) + frame(next(frames(packet_trace(1, traces[0]))) + orphan)
    failure = run(
        [exe, "observe-chain"], input=partial, check=False, capture_output=True
    )
    assert (
        failure.returncode == 2
        and not failure.stdout
        and b"incomplete channel message" in failure.stderr
    )
    for broken in (wire[:-1], frame(init) + packet_trace(1, traces[0], True)):
        failure = run(
            [exe, "observe-chain"], input=broken, check=False, capture_output=True
        )
        assert failure.returncode == 2 and not failure.stdout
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
                check=False,
                capture_output=True,
            )
            assert (
                result.returncode == 2
                and not result.stdout
                and b"no complete block decision" in result.stderr
            ), result.stderr


def packet_trace(height, raw, wrong_channel=False, *, claim_nil=False):
    from packets import packet
    from test import cli

    events = []
    nrs = num(1, height) + num(3, 3) + (num(5, 2**64 - 1) if height == 1 else b"")
    batch = frame(msg(1)) + packet(32, msg(1, nrs))
    for k, v in fields(next(frames(raw))):
        if k == 3:
            start = v
            continue
        op = dict(fields(v))
        if 1 in op:
            events.append(msg(8, v))
        elif 4 in op:
            batch += packet(33, msg(3, msg(1, op[4])))
        elif 5 in op:
            batch += packet(33, msg(5, num(1, height) + msg(3, op[5])))
        else:
            vote = dict(fields(op[2]))
            claim = num(1, height) + num(3, vote[1]) + msg(4, vote[4])
            if vote[4] != msg(2) or claim_nil:
                batch += packet(32, msg(8, claim))
            batch += packet(35, msg(9, claim + msg(5, num(1, 1) + num(2, 0))))
            batch += packet(33 if wrong_channel else 34, msg(6, msg(1, op[2])))
    stream = cli("packets", "encode", 37, data=batch)
    # Interleave fragments from a separate peer on the same channel.
    for i, fragment in enumerate(frames(stream)):
        events.append(msg(8, msg(3, b"relay") + msg(9, frame(fragment))))
        if i == 3:
            pol = num(1, height) + msg(3, num(1, 1) + num(2, 1))
            events.append(msg(8, msg(3, b"other") + msg(9, packet(33, msg(4, pol)))))
    return frame(num(3, start) + num(10, 37) + b"".join(events))


def compare_stores(init, traces, stored, states):
    # Preserve the original extension signatures, including randomized
    # secp256k1 signatures, when asking Rust to save the seen commits.
    records = []
    for trace, record in zip(traces, frames(stored), strict=True):
        for tag, event in fields(next(frames(trace))):
            if tag != 8:
                continue
            vote = dict(fields(dict(fields(event)).get(2, b"")))
            if not vote.get(10):
                continue
            commit = dict(fields(dict(fields(record))[3]))
            extended = num(1, commit[1]) + msg(3, commit[3])
            sig = (
                commit[4] + (msg(5, vote[9]) if vote.get(9) else b"") + msg(6, vote[10])
            )
            record += msg(6, extended + msg(4, sig))
        records.append(frame(record))
    blocks = check_output(
        ["target/nodestore_oracle", "--store"], input=b"".join(records)
    )
    state = check_output(["target/nodestore_oracle", "--state", "save"], input=states)
    expected = check_output(
        [exe, "node-recover"], input=frame(init) + frame(blocks) + frame(state)
    )
    mixed = frame(init)
    for i, (raw, trace) in enumerate(zip(records, traces, strict=True)):
        rec = dict(fields(next(frames(raw))))
        body = msg(1, rec[1]) + msg(2, rec[3])
        if 6 in rec:
            if i == 1:
                for ext in [b"", msg(3, rec[6][:-1] + bytes([rec[6][-1] ^ 1]))]:
                    bad = mixed + frame(msg(7, body + ext))
                    failure = run(
                        [exe, "observe-store"], input=bad, capture_output=True
                    )
                    assert failure.returncode == 2 and not failure.stdout
            body += msg(3, rec[6])
        mixed += frame(msg(7, body)) if i % 2 else trace
    assert check_output([exe, "observe-store"], input=mixed) == expected
    traces = frame(init) + b"".join(packet_trace(i, t) for i, t in enumerate(traces, 1))
    result = check_output([exe, "observe-store"], input=traces)
    b, s, j = frames(result)
    assert b == blocks and s == state and j
    assert result == expected
    return records
