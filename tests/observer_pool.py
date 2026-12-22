"""Check unsigned proposals and admission on the same app as observed commits."""

from subprocess import check_output

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num


def compare(init, traces, records):
    params = dict(fields(dict(fields(next(fields(init))[1]))[3]))
    maximum = dict(fields(params[1]))[1]
    activate = dict(fields(params.get(5, b""))).get(1, 0)
    extended = b""
    templates = []
    rows = list(frames(b"".join(records)))
    for record in rows:
        r = dict(fields(record))
        txs = [tx for k, tx in fields(dict(fields(r[1]))[2]) if k == 1]
        q = (
            msg(1, r[1])
            + msg(2, r[2])
            + msg(3, r[3])
            + num(5, maximum)
            + num(7, activate)
        )
        if extended:
            q += msg(6, extended)
        templates.append(frame(q + b"".join(msg(4, tx) for tx in txs)))
        extended = r.get(6, b"")

    def rust(raw):
        return list(frames(check_output(["target/nodestore_oracle"], input=raw)))

    prepare = rust(b"".join(templates))
    calls = iter(rust(b"".join(records)))
    pool = [b"\0" + init]
    stream = [init]
    expected = [0]

    def operation(raw, op):
        stream.append(raw)
        expected.append(len(pool))
        pool.append(op)

    for trace, record, request in zip(traces, rows, prepare, strict=True):
        block = dict(fields(record))[1]
        txs = [tx for k, tx in fields(dict(fields(block))[2]) if k == 1]
        for tx in txs:
            operation(msg(2, tx), b"\1" + tx)
            operation(msg(2, tx), b"\1" + tx)
            operation(msg(5, tx), b"\5" + tx)
        for _ in range(2):
            stream.append(msg(4))
            expected.extend([request, len(pool), block])
            pool.append(b"\0" + request)
        stream.append(next(frames(trace)))
        for command in (next(calls), next(calls), msg(11)):
            expected.append(len(pool))
            pool.append(b"\0" + command)
        for tx in txs:
            operation(msg(5, tx), b"\5" + tx)
    replies = list(
        frames(
            check_output(["target/mempool_oracle"], input=b"".join(map(frame, pool)))
        )
    )
    actual = frames(
        check_output([exe, "observe-stream"], input=b"".join(map(frame, stream)))
    )
    for i, (got, index) in enumerate(zip(actual, expected, strict=True)):
        want = index if isinstance(index, bytes) else replies[index]
        assert got == want, (i, len(got), len(want), got[:64], want[:64])
    print(len(expected), "stream admission, proposal and commit outputs matched")
