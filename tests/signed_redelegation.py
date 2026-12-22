"""Inject validly shaped evidence into new branches of two staking histories."""
from protocol import fields, frame, msg, num, oracle
from signed_replay import ROOT, values
from signed_check import execute


def history(name):
    stream = (ROOT / name / "abci.rec").read_bytes()
    return [r for r, _, _ in oracle(stream, True) if next(fields(r))[0] in (5, 20, 11)]


def check(requests, report, infraction, which, kind=1):
    branch = []
    commits = 0
    for req in requests:
        tag, block = next(fields(req))
        if tag == 20:
            header = dict(fields(block))
            if header[5] == infraction:
                votes = [dict(fields(v))[1] for v in values(header[2], 2)]
                total = sum(dict(fields(v))[3] for v in votes)
                evidence = (num(1, kind) + msg(2, votes[which]) + num(3, infraction)
                            + msg(4, header[6]) + num(5, total))
            if header[5] == report:
                req = msg(20, block + msg(3, evidence))
        if tag == 11:
            commits += 1
        branch.append(req)
    want = oracle(b"".join(map(frame, branch)))
    got = execute(branch)
    slashes = 0
    for (req, answer, _), actual in zip(want, got, strict=True):
        expected = next(fields(answer))
        assert actual == expected, (report, infraction, commits, next(fields(req))[0])
        assert actual[0] != 1
        if actual[0] == 21:
            slashes += sum(dict(fields(e))[1] == b"slash" for e in values(actual[1], 1))
    assert slashes
    return commits


if __name__ == "__main__":
    bonded = history("staking")
    exiting = history("staking-lifecycle")
    # A report can overlap a live redelegation, a separate undelegation,
    # or a validator already jailed for falling below minimum self-stake.
    count = sum(check(bonded, h, j, 0) for h, j in [(12, 10), (14, 11), (20, 10), (20, 13)])
    count += sum(check(exiting, h, 11, 1) for h in (12, 13, 14))
    count += check(exiting, 14, 11, 1, 2)
    print(f"Matched {count} commits and all block replies across eight evidence histories")
