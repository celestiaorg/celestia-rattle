"""Compare loopback HTTP status, MIME type and bytes against Go recordings."""

import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPResponse
from socket import create_connection, SHUT_WR
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory
from pathlib import Path

from status_rpc import public_config
from rpc import root, http_cases, exe, fixture, frames


def extra(name):
    doc = json.loads(
        gzip.decompress(
            (root.parent / "rpccorpus" / name / "corpus.json.gz").read_bytes()
        )
    )
    for item in doc["entries"]:
        if item["kind"] != "http":
            continue
        path = item["path"]
        if item["method"] == "POST":
            body = item.get("body", "")
            if path == "/" and body.startswith("{") and not body.startswith("{bad"):
                obj = json.loads(body)
                if obj.get("method") not in {"subscribe", "nope"}:
                    continue
            raw = body.encode()
        elif item["status"] == 404:
            raw = path.encode()
        else:
            continue
        yield (
            raw,
            item.get("resp", "").encode(),
            item["status"],
            item.get("content_type"),
            path,
        )


def chunks(address):
    encoding = b"Transfer-Encoding: Chunked"
    call = b'{"jsonrpc":"2.0","method":"health","id":5}'
    want = b'{"jsonrpc":"2.0","id":5,"result":{}}'
    limit = check_output(["target/rpc_oracle", "--body-limit"])

    def check(body, status=400, expected=b"", headers=encoding):
        with create_connection(address, timeout=10) as conn:
            conn.sendall(b"POST / HTTP/1.1\r\n" + headers + b"\r\n\r\n" + body)
            conn.shutdown(SHUT_WR)
            response = HTTPResponse(conn)
            response.begin()
            got = response.read()
            assert (response.status, got) == (status, expected), (
                body[:48],
                response.status,
                got[:100],
            )

    def chunk(data):
        return b"%X;tag=x\r\n" % len(data) + data + b"\r\n"

    check(
        b"".join(chunk(call[i : i + 1]) for i in range(len(call)))
        + b"0\r\nX-Test: ok\r\n\r\n",
        200,
        want,
    )
    check(chunk(call.ljust(16 << 20)) + b"0\r\n\r\n", 200, want)
    check(chunk(call) + b"1000000\r\n", expected=limit)
    check(b"", expected=limit, headers=b"Content-Length: 16777217")
    for bad in (
        b"",
        b"-1\r\n",
        b"+1\r\n",
        b"z\r\n",
        b"1\r\na",
        b"1\r\na\n\n",
        b"0\r\nContent-Length: 2\r\n\r\n",
        b"0\r\n",
        b"1;" + b"x" * 8190 + b"\r\n",
    ):
        check(bad)
    for bad in (
        encoding + b"\r\nContent-Length: 0",
        encoding + b"\r\n" + encoding,
        b"Transfer-Encoding: gzip",
    ):
        check(b"0\r\n\r\n", headers=bad)


def check(name, path, store, state):
    before = path.read_bytes()
    genesis = root.parent / "rpccorpus" / name / "genesis.json"
    config = path.with_suffix(".public")
    config.write_bytes(public_config(name))
    with Popen(
        [exe, "rpc-http", path, "0", store, state, genesis, config], stdout=PIPE
    ) as proc:
        try:
            host, port = proc.stdout.readline().decode().strip().split(":")
            assert host == "127.0.0.1"
            address = (host, int(port))

            def fetch(case):
                raw, want, status, mime, *target = case
                conn = HTTPConnection(*address, timeout=10)
                try:
                    if raw.startswith(b"/"):
                        conn.request("GET", raw.decode())
                    else:
                        conn.request(
                            "POST",
                            target[0] if target else "/",
                            raw,
                            {"Content-Type": "application/json"},
                        )
                    result = conn.getresponse()
                    body = result.read()
                    assert (
                        result.status == status
                        and result.getheader("Content-Type") == mime
                        and body == want
                    ), (
                        raw[:70],
                        result.status,
                        status,
                        result.getheader("Content-Type"),
                        mime,
                        body[:75],
                        want[:75],
                    )
                finally:
                    conn.close()

            cases = (
                list(extra(name))
                + list(http_cases(name))
                + list(
                    http_cases(
                        name,
                        {
                            "status",
                            "net_info",
                            "genesis",
                            "genesis_chunked",
                            "data_commitment",
                            "data_root_inclusion_proof",
                            "prove_shares",
                            "prove_shares_v2",
                            "block_results",
                            "tx",
                            "tx_search",
                            "block_search",
                            "consensus_params",
                            "validators",
                            "signed_block",
                            "block",
                            "blockchain",
                            "header",
                            "commit",
                            "block_by_hash",
                            "header_by_hash",
                        },
                    )
                )
            )
            with ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(fetch, cases))
            chunks(address)
            for header, status in [
                (b"Content-Length: 1\r\nContent-Length: 2", 400),
                (b"Host: localhost", 411),
            ]:
                with create_connection(address, timeout=5) as conn:
                    conn.sendall(b"POST / HTTP/1.1\r\n" + header + b"\r\n\r\n")
                    assert int(conn.makefile("rb").readline().split()[1]) == status
            fetch(cases[0])
            print(name, len(cases), "HTTP responses and framing checks passed")
        finally:
            proc.terminate()
    assert path.read_bytes() == before


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for name in ("staking", "ibc", "blob"):
            path = Path(tmp) / name
            store = path.with_suffix(".blocks")
            blocks, consensus, journal = frames(
                check_output([exe, "import-blocks"], input=b"".join(fixture(name)))
            )
            store.write_bytes(blocks)
            path.write_bytes(journal)
            state = path.with_suffix(".state")
            state.write_bytes(consensus)
            check(name, path, store, state)
