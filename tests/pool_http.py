"""Compare sequential CheckTx, CAT admission and transient status over HTTP."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from subprocess import Popen, PIPE, check_output
from tempfile import TemporaryDirectory

from rpc import exe, frames, fixture, http_cases
from rpc_restart import test
from tx_rpc import normalize, methods


@contextmanager
def server(path, *archive):
    before = path.read_bytes()
    with Popen([exe, "rpc-pool-http", path, "0", *archive], stdout=PIPE) as proc:
        try:
            host, port = proc.stdout.readline().decode().strip().split(":")

            def fetch(raw, status=200, mime="application/json"):
                conn = HTTPConnection(host, int(port), timeout=10)
                try:
                    if raw.startswith(b"/"):
                        conn.request("GET", raw.decode())
                    else:
                        conn.request(
                            "POST", "/", raw, {"Content-Type": "application/json"}
                        )
                    res = conn.getresponse()
                    body = res.read()
                    assert (res.status, res.getheader("Content-Type")) == (
                        status,
                        mime,
                    ), (raw[:80], res.status, status, body[:140])
                    return body
                finally:
                    conn.close()

            yield fetch
        finally:
            proc.terminate()
    assert before == path.read_bytes()


def signed(path, stream, expected, replay, results, priced):
    with server(path, "--minimum-gas-price=1.5") as fetch:
        for req, want in zip(frames(stream), priced, strict=True):
            assert fetch(req) == want
    with server(path) as fetch:
        for req, want in zip(frames(stream), expected, strict=True):
            assert fetch(req) == want
    broadcast, status, listing, count = frames(replay)
    with server(path) as fetch:
        assert json.loads(fetch(count))["result"]["total"] == "0"
        malformed = b"[" + broadcast + b",false]"
        assert json.loads(fetch(malformed, 500))["error"]["code"] == -32700
        oversized = b"[" + b",".join([broadcast] * 11) + b"]"
        assert json.loads(fetch(oversized))["error"]["code"] == -32600
        assert json.loads(fetch(count))["result"]["total"] == "0"
        with ThreadPoolExecutor(max_workers=4) as pool:
            admissions = [json.loads(r) for r in pool.map(fetch, [broadcast] * 8)]
        assert sum(r.get("result") == results[0] for r in admissions) == 1
        errors = [r["error"]["data"] for r in admissions if "error" in r]
        assert errors == ["tx already exists in mempool"] * 7, errors
        for req, want in zip([status, listing, count], results[1:], strict=True):
            assert json.loads(fetch(req))["result"] == want
    with server(path) as fetch:
        assert json.loads(fetch(status))["result"]["status"] == "UNKNOWN"


def recorded(name, tmp):
    blocks, _, journal = frames(
        check_output([exe, "import-blocks"], input=b"".join(fixture(name)))
    )
    store = tmp / "blocks"
    store.write_bytes(blocks)
    path = tmp / "journal"
    path.write_bytes(journal)
    cases = list(http_cases(name, methods))
    changed = 0
    with server(path, store) as fetch:
        for req, want, status, mime in cases:
            got = fetch(req, status, mime)
            if got != want:
                assert b"tx parse error [" in want and normalize(got) == normalize(
                    want
                ), (req[:48], got[:140], want[:140])
                changed += 1
    print(name, len(cases), "pool responses,", changed, "normalized decoder logs")


if __name__ == "__main__":
    for name in ("empty", "v9-empty", "staking", "ibc", "blob"):
        with TemporaryDirectory() as tmp:
            if name.endswith("empty"):
                test(name, Path(tmp), signed)
            else:
                recorded(name, Path(tmp))
