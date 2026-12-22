"""Replay recorded Go WebSocket conversations and exercise frame boundaries."""

import gzip
import json
import os
from contextlib import contextmanager, closing, ExitStack
from http.client import HTTPConnection
from pathlib import Path
from socket import create_connection
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory

from rpc import root, exe, fixture, frames


def frame(data, op=1, fin=True):
    mask = os.urandom(4)
    n = len(data)
    size = (
        bytes([n])
        if n < 126
        else b"\x7e" + n.to_bytes(2)
        if n <= 65535
        else b"\x7f" + n.to_bytes(8)
    )
    return (
        bytes([fin * 128 + op, 128 + size[0]])
        + size[1:]
        + mask
        + bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    )


def read(f):
    h, n = f.read(2)
    assert h & 128 and n < 128
    if n >= 126:
        n = int.from_bytes(f.read(2 if n == 126 else 8))
    data = f.read(n)
    assert len(data) == n
    return h & 15, data


@contextmanager
def session(addr, extra=b""):
    with create_connection(addr, timeout=5) as conn, conn.makefile("rb") as f:
        conn.sendall(
            b"GET /websocket HTTP/1.1\r\nHost: localhost\r\nConnection: keep-alive, Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n"
            + extra
        )
        assert f.readline().startswith(b"HTTP/1.1 101")
        headers = {}
        while (line := f.readline()) != b"\r\n":
            k, v = line.split(b":", 1)
            headers[k.lower()] = v.strip()
        assert headers[b"sec-websocket-accept"] == b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
        yield conn, f


def replay(name, addr):
    d = json.loads(
        gzip.decompress(
            (root.parent / "rpccorpus" / name / "corpus.json.gz").read_bytes()
        )
    )
    w = next(i for i in d["entries"] if i["kind"] == "ws")
    with session(addr) as (conn, f):
        for i, (call, want) in enumerate(zip(w["send"], w["frames"], strict=True)):
            conn.sendall(frame(call.encode()))
            if want == "<none>":
                # The Go recorder lost the socket on notification timeout.
                # Check silence using a ping barrier and continue on this socket.
                if "id" not in json.loads(call):
                    conn.sendall(frame(b"barrier", 9))
                    assert read(f) == (10, b"barrier")
                else:
                    op, raw = read(f)
                    assert (
                        op == 1
                        and json.loads(raw)["id"] == 15
                        and "validators" in json.loads(raw)["result"]
                    )
                continue
            op, got = read(f)
            assert (op, got) == (1, want.encode()), (name, i, op, got[:210], want[:210])
        conn.sendall(frame(b"\x03\xe8", 8))
        assert read(f) == (8, b"\x03\xe8")
    print(name, "matched recorded replies and notification barrier")


def boundaries(addr):
    raw = b'{"id":1,"method":"health"}'
    want = (1, b'{"jsonrpc":"2.0","id":1,"result":{}}')
    with session(addr, frame(raw[:4], 1, False)) as (c, f):
        c.sendall(frame(b"tick", 9) + frame(raw[4:], 0))
        assert read(f) == (10, b"tick") and read(f) == want
        for data in [raw.ljust(126), raw.ljust(65536), raw + b" trailing"]:
            c.sendall(frame(data, 2))
            assert read(f) == want
    for bad, code in [
        (b"\x81\x00", 1002),
        (frame(b"", 0), 1002),
        (frame(b"\xff"), 1007),
        (frame(b"bad", 9, False), 1002),
        (b"\x81\xff" + (1000001).to_bytes(8), 1009),
    ]:
        with session(addr, bad) as (_, f):
            assert read(f) == (8, code.to_bytes(2))


def parallel(addr):
    def request(peer, method, query=None):
        conn, f = peer
        params = {} if query is None else {"query": query}
        conn.sendall(
            frame(json.dumps(dict(id=7, method=method, params=params)).encode())
        )
        op, data = read(f)
        assert op == 1
        result = json.loads(data)
        assert result["id"] == 7
        return result.get("error", {}).get("data")

    with ExitStack() as peers:
        clients = [peers.enter_context(session(addr)) for _ in range(6)]
        for client in clients:
            assert request(client, "subscribe", "a=1") is None
        for i in range(2, 6):
            assert request(clients[0], "subscribe", f"a={i}") is None
        assert (
            request(clients[0], "subscribe", "a=6")
            == "max_subscriptions_per_client 5 reached"
        )
        assert request(clients[0], "unsubscribe_all") is None
        assert request(clients[1], "unsubscribe", "a = 1") is None
        assert request(clients[2], "subscribe", "a = 1") == "already subscribed"
        with closing(HTTPConnection(*addr, timeout=5)) as http:
            http.request("GET", "/health")
            assert http.getresponse().status == 200
            http.request("GET", "/websocket")
            response = http.getresponse()
            assert (
                response.status == 400
                and response.getheader("Sec-WebSocket-Version") == "13"
            )
            assert response.read() == b"Bad Request\n"


def run(name, tmp):
    paths = [Path(tmp) / n for n in ("blocks", "state", "journal")]
    for path, data in zip(
        paths,
        frames(check_output([exe, "import-blocks"], input=b"".join(fixture(name)))),
        strict=True,
    ):
        path.write_bytes(data)
    with Popen([exe, "rpc-http", paths[2], "0", *paths[:2]], stdout=PIPE) as proc:
        try:
            host, port = proc.stdout.readline().strip().decode().split(":")
            addr = (host, int(port))
            replay(name, addr)
            boundaries(addr)
            parallel(addr)
        finally:
            proc.terminate()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for n in ("staking", "ibc", "blob"):
            run(n, tmp)
