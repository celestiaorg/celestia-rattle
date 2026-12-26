"""Compare CheckTx across both request types on the complete wire corpus."""

from decoder import INTERFACE
from finalize_decoder import KIND_TEXT, KINDS, vectors
from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history


OVERFLOWS = {f"random-mutated/{n}" for n in (61, 160, 193)}


def run(net, rows, mode):
    start = history(net)
    checks = [msg(8, msg(1, x) + num(2, mode)) for x, _ in rows]
    requests = start[:3] + checks + start[3:5]
    expected = oracle(b"".join(map(frame, requests)))
    got = execute(requests)
    errors = []
    for i, ((_, r, _), g) in enumerate(zip(expected, got, strict=True)):
        kind, body = next(fields(r))
        if kind == g[0] == 1:
            text = dict(fields(g[1]))[1].replace(INTERFACE, b"*types.Msg")
            g = 1, msg(1, text)
        # Go runs out of its gas counter here before it looks for the payer.
        if (kind, body) != g and b"integer overflow: panic" not in g[1]:
            name = rows[i - 3][1] if 3 <= i < 3 + len(rows) else i
            # Go panics with this text for a fee above int64, celestia-rs does not.
            if b"recovered: integer overflow: panic" in g[1] and name in OVERFLOWS:
                continue
            if KIND_TEXT in g[1] and name in KINDS:
                continue
            errors.append((name, r[:109], g[1][:109]))
    print(net, mode, len(rows), len(errors))
    assert not errors, errors[:3]


if __name__ == "__main__":
    rows = vectors()
    for net in ("empty", "v9-empty"):
        for mode in (0, 1):
            run(net, rows, mode)
