"""Compare ABCI query contexts and Comet-backed SDK routes with the Rust app."""

from pathlib import Path
import re
from protocol import fields, frame, msg, num, oracle
from query_wire import as_go, probes
from signed_check import execute
from signed_redelegation import history


def rows():
    table = (
        Path("src/query_schema.rt")
        .read_text()
        .split("pub static NODE_PATHS")[1]
        .split("];")[0]
    )
    paths = re.findall(r'"(/[^"]+)"', table)
    assert len(paths) == 15
    common = list(dict.fromkeys(raw for _, raw in probes()))
    for path in paths:
        p = msg(2, path.encode())
        for height in (0, 1, 2, 100, 2**64 - 1):
            for prove in (0, 1):
                yield msg(6, p + num(3, height) + num(4, prove))
        for raw in common + [
            msg(1, b"abc"),
            msg(1, b"g0"),
            msg(1, b"01"),
            msg(1, b"\xff"),
            msg(1, b"a") * 21,
            msg(1, num(2, 2**64 - 1)),
            msg(2, num(3, 2**64 - 1)),
            msg(6, b"test"),
        ]:
            yield msg(6, p + msg(1, raw))
        if path.endswith("/ABCIQuery"):
            for name in (
                b"",
                b"/app/version",
                b"/app/simulate",
                b"/app",
                b"/p2p/filter/id/test",
                b"/store/bank/key",
                b"/custom/other",
                b"/cosmos.bank.v1beta1.Query/Params",
                b"/",
            ):
                yield msg(6, p + msg(1, msg(1, b"abc") + msg(2, name)))


def run(net):
    seq = history(net)[:5]
    qs = list(rows())
    requests = qs[:10] + seq[:1] + qs[:10] + seq[1:] + qs
    responses = oracle(b"".join(map(frame, requests)))
    results = execute(requests, latest_proofs=True)
    errors = []
    asked = set(qs)
    for q, (_, raw, _), got in zip(requests, responses, results, strict=True):
        # The stream of the chain is not a query.
        sent = dict(fields(next(fields(q))[1])).get(1, b"") if q in asked else b""
        expected = as_go(next(fields(raw)), sent)
        if expected != got:
            errors.append((q[:80], expected[1][:155], got[1][:155]))
    print(net, len(requests) - 5, len(errors))
    for error in errors[:8]:
        print(*error)
    assert not errors


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
