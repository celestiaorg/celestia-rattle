"""Compare CheckTx across both request types on the complete wire corpus."""

from finalize_decoder import vectors
from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history


def run(net, rows, mode):
    start = history(net)
    checks = [msg(8, msg(1, x) + num(2, mode)) for x, _ in rows]
    requests = start[:3] + checks + start[3:5]
    expected = oracle(b"".join(map(frame, requests)))
    got = execute(requests)
    errors = []
    for i, ((_, r, _), g) in enumerate(zip(expected, got, strict=True)):
        if next(fields(r)) != g:
            name = rows[i - 3][1] if 3 <= i < 3 + len(rows) else i
            errors.append((name, r[:109], g[1][:109]))
    print(net, mode, len(rows), len(errors))
    assert not errors, errors[:3]


if __name__ == "__main__":
    rows = vectors()
    for net in ("empty", "v9-empty"):
        for mode in (0, 1):
            run(net, rows, mode)
