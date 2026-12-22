"""Run archived queries and compare new predicates to live celestia-rs indexers."""

import json
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from block_rpc import same
from protocol import fields, frame, frames, uint
from rpc import exe, fixture, http_cases


def predicates(entries):
    for tx in (True, False):
        tag = "tx.height" if tx else "block.height"
        for expr in [
            "",
            "x",
            "invalid==",
            "attr EXISTS",
            "x.a CONTAINS 7",
            "x='bad",
            "x > TIME 1800-01-01T00:00:00Z",
            "x < DATE 2020-13-01",
            tag + "='3'",
            tag + "=1",
            tag + "=1.5",
            tag + ">1.5",
            tag + "=3 AND " + tag + ">5",
            tag + "=2 AND " + tag + "=4",
            tag + ">=7 AND " + tag + "<11",
            tag + " EXISTS",
            tag + "<2 AND " + tag + "<5",
            tag + ">1 AND " + tag + "<5 AND " + tag + ">3",
            tag + "=0",
            "tx.hash='abcd'",
            "tx.hash='zz'",
        ]:
            yield tx, expr
        for h in (6, 9, 12):
            for tail in [
                f"='{h}'",
                f"={h}.5",
                f"<{h} AND {tag}<{h + 3}",
                f"<={h} AND {tag}<{h + 1}",
                f">{h} AND {tag}>1",
                f"={h} AND message.sender EXISTS",
            ]:
                yield tx, tag + tail
        keys = {}
        for key, raw in entries.items():
            if not key.startswith(b"abciResponsesKey:"):
                continue
            for n, value in fields(raw):
                if tx and n == 2:
                    events = [e for k, e in fields(value) if k == 7]
                elif not tx and n == 1:
                    events = [value]
                else:
                    continue
                for e in events:
                    typ = dict(fields(e))[1].decode()
                    attrs = [dict(fields(a)) for k, a in fields(e) if k == 2]
                    for attr in attrs:
                        if attr.get(3):
                            keys.setdefault(
                                typ + "." + attr[1].decode(), attr.get(2, b"").decode()
                            )
        for k, v in sorted(keys.items())[:35]:
            yield tx, f"{k} EXISTS AND {tag}>3 AND {tag}<12"
            if len(v) < 80 and "'" not in v:
                yield tx, f"{k}='{v}' AND {tag}<=8"
            yield tx, f"{k} EXISTS AND message.sender EXISTS"


def test(n, path):
    init, data = fixture(n)
    blocks = path.with_suffix(".blocks")
    state = path.with_suffix(".consensus")
    if not state.exists():
        b, s, j = frames(check_output([exe, "import-blocks"], input=init + data))
        blocks.write_bytes(b)
        state.write_bytes(s)
        path.write_bytes(j)
    db = frames(state.read_bytes())
    entries = dict(zip(db, db))
    raw = frames(data)
    pairs = list(zip(raw, raw))
    vectors = list(predicates(entries))
    stream = uint(len(pairs)) + b"".join(
        frame(block) + frame(entries[f"abciResponsesKey:{i + 1}".encode()])
        for i, (block, _) in enumerate(pairs)
    )
    stream += b"".join(frame(bytes([int(tx)]) + expr.encode()) for tx, expr in vectors)
    rust = list(frames(check_output(["target/rpc_oracle", "--search"], input=stream)))
    go = list(http_cases(n, {"tx_search", "block_search"}))
    calls = [r for r, *_ in go]
    for tx, expr in vectors:
        method = "tx_search" if tx else "block_search"
        calls.append(
            json.dumps(
                {
                    "method": method,
                    "id": 1,
                    "params": {"query": expr, "per_page": "100", "order_by": "asc"},
                }
            ).encode()
        )
    out = frames(
        check_output(
            [exe, "rpc", path, blocks, state], input=b"".join(map(frame, calls))
        )
    )
    for _, b, *_ in go:
        same(next(out), b)
    errors = []
    for (tx, expr), expected, reply in zip(vectors, rust, out, strict=True):
        doc = json.loads(reply)
        if "error" in doc:
            got = "!" + doc["error"]["data"]
        else:
            result = doc["result"]
            if tx:
                items = [f"{r['height']}:{r['index']}" for r in result["txs"]]
            else:
                items = [r["block"]["header"]["height"] for r in result["blocks"]]
            got = ",".join(items)
            if int(result["total_count"]) != len(expected.split(b",")) * (
                expected != b""
            ):
                got = "count " + result["total_count"]
            expected = b",".join(expected.split(b",")[:100])
        if got.encode() != expected:
            errors.append((expr[:63], got[:62], expected[:62]))
    print(
        n,
        len(go),
        "Go replies",
        len(vectors),
        "Rust predicates",
        len(errors),
        "differences",
    )
    for err in errors[:12]:
        print(err)
    return len(errors)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        assert sum(test(n, Path(tmp) / n) for n in ("staking", "ibc", "blob")) == 0
