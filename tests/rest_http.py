"""Run Rust gateway expectations through loopback HTTP/1.1."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from subprocess import Popen, PIPE, check_output
from tempfile import TemporaryDirectory
from protocol import fields, frame, frames
from rest import cases, prepare, exe, request


def compare(path, net):
    history = prepare(path, net)
    queries = [q for _, q in cases()]
    queries.extend(
        request("/cosmos/tx/v1beta1/" + name, "POST", body)
        for name in ("decode", "simulate")
        for body in (b"{}", b'{"tx_bytes":"CgA="}')
    )
    expected = list(
        frames(
            check_output(
                ["target/rest_oracle"], input=history + b"".join(map(frame, queries))
            )
        )
    )
    with Popen([exe, "rest-http", path, "0"], stdout=PIPE) as server:
        try:
            addr = server.stdout.readline().strip().decode()

            def check(pair):
                q, w = map(lambda x: dict(fields(x)), pair)
                headers = {}
                if 3 in q:
                    headers["X-Cosmos-Block-Height"] = q[3].decode()
                chunked = bool(q[4])
                body = [q[4][:1], q[4][1:]] if chunked else None
                with closing(HTTPConnection(addr, timeout=10)) as conn:
                    conn.request(
                        q[1].decode(),
                        q[2].decode(),
                        body,
                        headers,
                        encode_chunked=chunked,
                    )
                    resp = conn.getresponse()
                    raw = resp.read()
                    assert resp.getheader("Content-Type") == "application/json"
                    assert (resp.status, raw) == (w[1], w[2]), (
                        q,
                        resp.status,
                        raw[:100],
                        w[1],
                        w[2][:100],
                    )

            with ThreadPoolExecutor(4) as pool:
                list(pool.map(check, zip(queries, expected, strict=True)))
            print(net, len(queries), "REST HTTP replies matched")
        finally:
            server.kill()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for net in ("staking", "blob", "ibc"):
            compare(Path(tmp) / net, net)
