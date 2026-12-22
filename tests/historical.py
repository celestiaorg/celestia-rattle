"""Compare live Rust queries with Rattle reads of retained historical roots."""

from commit_vectors import check_output, exe
from protocol import fields, frame, frames, msg, num, oracle


def compare_history(records, methods, *, ibc_fixture=False):
    requests, probes = [], []
    height = 0
    for r in records:
        requests.append(r)
        if next(fields(r))[0] != 11:
            continue
        height += 1
        for path, data in methods(height):
            q = msg(6, msg(1, data) + msg(2, path) + num(3, height))
            requests.append(q)
            probes.append(q)
    # The reference in-memory store discards older versions after each commit.
    expected = oracle(b"".join(map(frame, requests)), ibc_fixture=ibc_fixture)
    if ibc_fixture:
        mode = "abci-signed-ibc-fixture"
    else:
        mode = "abci-signed"
        expected.sort(key=lambda row: next(fields(row[0]))[0] == 6)
        requests = records + probes
    actual = check_output([exe, mode], input=b"".join(map(frame, requests)))
    for i, ((q, a, _), r) in enumerate(zip(expected, frames(actual), strict=True)):
        assert a == r, (i, q[:155], a[:220], r[:220])
    return [a for q, a, _ in expected if next(fields(q))[0] == 6]
