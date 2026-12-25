"""Compare the encoded state after every trusted ABCI transition with nodestore."""

import sys
from subprocess import check_output, run

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num, oracle
from signed_replay import recorded
from standalone import NETWORKS


def compare(net, records):
    finals = []
    data = b""
    for r, a, _ in records:
        tag, body = next(fields(r))
        if tag == 5:
            data = frame(body) + frame(next(fields(a))[1])
        if tag == 20 and next(fields(a))[0] == 21:
            req = dict(fields(body))
            if 20 not in req:
                continue
            finals.append((req, next(fields(a))[1]))
    if not finals:
        assert net in ("ibc-edge", "ibc-upgrades")
        return 0
    for i, (req, resp) in enumerate(finals):
        # The last ABCI recording lacks the next header's part-set ID.
        # Use a synthetic parts hash for that final transition only.
        bid = (
            dict(fields(finals[i + 1][0][20]))[5]
            if i + 1 < len(finals)
            else msg(1, req[4]) + msg(2, num(1, 1) + msg(2, bytes(32)))
        )
        if net == "empty" and i == 0:
            prefix = data + frame(bid) + frame(req[20])
            for updates, error in [
                (msg(4, msg(1)), b"consensus parameter"),
                (msg(4, msg(5, num(1, 1))), b"activation"),
                (
                    msg(3, msg(1, msg(1, bytes(32))) + num(2, 2**64 - 1)),
                    b"invalid validator change",
                ),
            ]:
                bad = run(
                    [exe, "consensus", "state"],
                    input=prefix + frame(resp + updates),
                    check=False,
                    capture_output=True,
                )
                assert bad.returncode == 2 and not bad.stdout and error in bad.stderr, (
                    bad.stderr
                )
        data += frame(bid) + frame(req[20]) + frame(resp)
    expected = check_output(["target/nodestore_oracle", "--state"], input=data)
    actual = check_output([exe, "consensus", "state"], input=data)
    for height, (a, b) in enumerate(zip(frames(actual), frames(expected), strict=True)):
        if a != b:
            x, y = dict(fields(a)), dict(fields(b))
            raise AssertionError(
                (
                    net,
                    height,
                    [
                        (k, str(x.get(k))[:90], str(y.get(k))[:90])
                        for k in x.keys() | y.keys()
                        if x.get(k) != y.get(k)
                    ],
                )
            )
    compare_store(data, list(frames(actual)), finals)
    return len(finals) + 1


def compare_store(data, states, finals):
    tip = len(finals)
    saves = b"".join(
        frame(num(1, 1) + msg(2, state) + msg(3, result))
        for state, (_, result) in zip(states[1:], finals, strict=True)
    )
    for mode in ["save", "read", "discard", "bootstrap", "prune"]:
        expected = check_output(
            ["target/nodestore_oracle", "--state", mode], input=data
        )
        boot = mode == "bootstrap"
        req = frame(num(1, int(mode == "discard")) + num(2, int(boot)))
        req += frame(states[-1]) if boot else frame(states[0]) + saves
        if mode == "prune":
            req += frame(num(1, 5) + num(2, 1) + num(3, tip) + num(4, tip // 2))
        if mode == "read":
            req += b"".join(
                frame(num(1, k) + num(2, h))
                for h in range(1, tip + 3)
                for k in [2, 3]
                if k == 2 or h <= tip + 1
            )
        else:
            req += frame(num(1, 6))
        replies = frames(check_output([exe, "state-store"], input=req))
        results = [dict(fields(r))[1] for r in replies if r]
        if mode == "read":
            for i, (a, b) in enumerate(zip(results, frames(expected), strict=True)):
                assert a == b, (mode, i, len(a), len(b))
        else:
            assert results == [expected], (mode, len(results[0]), len(expected))


if __name__ == "__main__":
    for net in sys.argv[1:] or NETWORKS:
        print(
            net,
            compare(net, oracle(recorded(net), True)),
            "state records matched",
        )
