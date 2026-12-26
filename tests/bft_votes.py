"""Owned vote sets of the consensus core against the transcript checker."""

from subprocess import check_output

from commit_vectors import exe
from height_votes import fixture, history
from protocol import fields, frame, frames, msg


def late_conflict():
    """A vote for the winner replaces a conflicting one, and then arrives again."""
    header, vote, a, b, _, _ = fixture(0)
    ops = [vote(0, 3, b), vote(0, 0), vote(0, 1), vote(0, 2)]
    ops += [vote(0, 3), vote(0, 3), vote(0, 3, b)]
    return header + b"".join(msg(8, o) for o in ops)


if __name__ == "__main__":
    raw = b"".join(frame(history(i, e)) for i in range(40) for e in (0, 3))
    raw += b"".join(frame(history(42, 3, n)) for n in [4, 63, 64, 65, 130])
    raw += frame(late_conflict())
    expected = check_output([exe, "consensus", "height-votes"], input=raw)
    actual = check_output([exe, "bft", "votes"], input=raw)
    count = 0
    for i, (a, b) in enumerate(zip(frames(actual), frames(expected), strict=True)):
        for j, ((_, x), (_, y)) in enumerate(zip(fields(a), fields(b), strict=True)):
            count += 1
            assert x == y, (i, j, dict(fields(x)), dict(fields(y)))
    print(count, "vote operations matched")
