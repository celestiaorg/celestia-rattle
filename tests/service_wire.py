"""ABCI node and tx services preserve Prost errors, including field context."""

from protocol import fields, frame, msg, num, oracle
from query_routes import query
from query_wire import probes
from signed_check import execute
from signed_redelegation import history


def rows():
    paths = [
        b"/cosmos.base.node.v1beta1.Service/" + name for name in (b"Config", b"Status")
    ]
    paths.extend(
        b"/cosmos.tx.v1beta1.Service/" + name
        for name in (
            b"TxEncode",
            b"TxDecode",
            b"TxEncodeAmino",
            b"TxDecodeAmino",
            b"Simulate",
        )
    )
    common = list(dict.fromkeys(raw for _, raw in probes()))
    for path in paths:
        for data in common + [
            b"\x0a",
            b"\x08\x01",
            b"\x18",
            b"\x1a\x02",
            msg(1, b"\x80"),
            msg(1, b"\x0a\x02"),
            msg(2, b"\x80"),
            msg(1, b"\x80") + msg(1, b"\x01"),
        ]:
            yield path, data
        if path.endswith((b"/TxEncode", b"/Simulate")):
            for raw in (
                num(1, 1),
                b"\x10",
                msg(1, b"\x08"),
                msg(1, b"\x0a\x01"),
                msg(1, msg(1, b"\x08")),
                msg(2, msg(1, msg(2, b"\x08"))),
            ):
                yield path, msg(1, raw)


def run(net):
    qs = list(rows())
    requests = history(net)[:3] + [query(p, data) for p, data in qs]
    responses = oracle(b"".join(map(frame, requests)))[3:]
    results = execute(requests)[3:]
    failures = []
    for (p, data), (_, raw, _), got in zip(qs, responses, results, strict=True):
        expected = next(fields(raw))
        if expected != got:
            failures.append(
                (p.split(b"/")[-1], data[:16], expected[1][:155], got[1][:155])
            )
    print(net, len(results), len(failures))
    assert not failures, failures[:4]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
