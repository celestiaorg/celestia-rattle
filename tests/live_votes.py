"""Feed actual signed consensus decisions to both HeightVoteSet implementations."""

from subprocess import check_output

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num, oracle


def verify_history(init, rows, committees, enable):
    blocks = []
    requests = []
    targets = []
    for raw, committee in zip(rows, committees, strict=True):
        decision = dict(fields(dict(fields(raw))[7]))
        blocks.append(
            frame(msg(1, decision[1]) + msg(2, committee) + msg(3, decision[2]))
        )
        header = dict(fields(dict(fields(decision[1]))[1]))
        data = list(fields(decision.get(3, decision[2])))
        commit = dict(data)
        height = commit[1]
        round_number = commit.get(2, 0)
        req = msg(1, header[2]) + num(2, height) + msg(5, committee)
        req += msg(6, header[8]) + num(7, enable)
        if round_number:
            req += msg(8, num(1, 1) + num(2, round_number))
        signed = [dict(fields(s)) for k, s in data if k == 4]
        power = [dict(fields(v))[3] for k, v in fields(committee) if k == 1]
        assert len(signed) == len(power)
        weight = 0
        for i, sig in enumerate(signed):
            if sig[1] == 1:
                continue
            weight += power[i]
            vote = num(1, 2) + num(2, height) + num(3, round_number)
            vote += msg(4, commit[3] if sig[1] == 2 else msg(2))
            vote += msg(5, sig[3]) + msg(6, sig[2]) + num(7, i) + msg(8, sig[4])
            if 6 in sig:
                vote += msg(9, sig.get(5, b"")) + msg(10, sig[6])
            req += msg(8, num(1, 2) + msg(4, str(i).encode()) + msg(5, vote))
        requests.append(frame(req))
        targets.append((commit[3], weight))
    batch = b"".join(requests)
    reference = check_output(["target/nodestore_oracle", "--height-votes"], input=batch)
    assert check_output([exe, "consensus", "height-votes"], input=batch) == reference
    for raw, (block, weight) in zip(frames(reference), targets, strict=True):
        steps = [dict(fields(step)) for k, step in fields(raw) if k == 1]
        assert all(s.get(2, 0) in (0, 1) for s in steps)
        assert steps[-1][6] == weight and steps[-1][9] == block

    calls = list(
        frames(check_output(["target/nodestore_oracle"], input=b"".join(blocks)))
    )
    assert len(calls) == 2 * len(rows)
    raw = frame(init) + b"".join(
        frame(p) + frame(f) + frame(msg(11))
        for p, f in zip(calls[::2], calls[1::2], strict=True)
    )
    expected = oracle(raw)
    assert len(expected) == 1 + 3 * len(rows)
    history = frame(init) + b"".join(map(frame, rows))
    actual = check_output([exe, "observe-chain"], input=history)
    assert list(frames(actual)) == [r for _, r, _ in expected]
