"""Compare the encoded state after every trusted ABCI transition with nodestore."""

import sys
from subprocess import check_output, run

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num, oracle
from standalone import NETWORKS, ROOT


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
                (msg(3, msg(1, msg(1, bytes(32))) + num(2, 2**64 - 1)), b"invalid validator change"),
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
    return len(finals) + 1


if __name__ == "__main__":
    for net in sys.argv[1:] or NETWORKS:
        print(
            net,
            compare(net, oracle((ROOT / net / "abci.rec").read_bytes(), True)),
            "state records matched",
        )
