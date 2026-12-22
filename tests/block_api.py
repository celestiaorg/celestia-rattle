"""Replay gRPC block service payloads, stream order and error statuses."""

from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from protocol import fields, frame, frames, msg, num
from rpc import exe, fixture, gzip, json, root


def request(item):
    method = item["grpc"].encode()
    req = msg(1, method) + msg(2, bytes.fromhex(item.get("req", "")))
    if method.endswith(b"/Status"):
        # Only node-specific fields are supplied. Rebuild sync info, validator address and power.
        status = dict(fields(bytes.fromhex(item["frames"][0])))
        pubkey = dict(fields(status[3]))[2]
        req += msg(
            3,
            msg(1, status[1])
            + msg(2, pubkey)
            + num(3, dict(fields(status[2])).get(9, 0)),
        )
    return req


def test(n, path):
    store = path.with_suffix(".blocks")
    state = path.with_suffix(".consensus")
    if not state.exists():
        b, s, _ = frames(
            check_output([exe, "import-blocks"], input=b"".join(fixture(n)))
        )
        store.write_bytes(b)
        state.write_bytes(s)
    doc = json.loads(
        gzip.decompress((root.parent / "rpccorpus" / n / "corpus.json.gz").read_bytes())
    )
    cases = [r for r in doc["entries"] if r["kind"] == "grpc"]
    stream = b"".join(frame(request(item)) for item in cases)
    results = frames(check_output([exe, "block-api", store, state], input=stream))
    errors = []
    for item, response in zip(cases, results, strict=True):
        if "frames" in item:
            expected = b"".join(msg(1, bytes.fromhex(v)) for v in item["frames"])
        else:
            expected = num(2, item["code"]) + msg(3, item["message"].encode())
        if expected != response:
            i = next(
                (i for i, (a, b) in enumerate(zip(expected, response)) if a != b),
                min(len(expected), len(response)),
            )
            errors.append(
                (
                    item["grpc"].split("/")[-1],
                    item.get("req", "")[:12],
                    i,
                    len(response),
                    len(expected),
                    response[i : i + 28],
                    expected[i : i + 28],
                )
            )
    print(n, len(cases), len(errors), "differences")
    for err in errors[:6]:
        print(err)
    return len(errors)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        assert sum(test(n, Path(tmp) / n) for n in ("staking", "ibc", "blob")) == 0
