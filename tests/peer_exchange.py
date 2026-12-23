"""Compare PEX framing and seed responses with CometBFT and celestia-rs."""

import json
from contextlib import contextmanager
from subprocess import PIPE, Popen, check_output, run
from tempfile import NamedTemporaryFile, TemporaryFile

from commit_vectors import exe, root
from protocol import fields, frame, frames, msg, num
from test import cli

CHAIN = "local-pex"
RUST = "target/peer_oracle"


def encode(peers):
    q = num(1, 1) if peers is None else b"".join(msg(2, p.encode()) for p in peers)
    return next(frames(cli("peer", "pex", data=frame(q))))


def vectors():
    samples = {
        "request": None,
        "addrs_empty": [],
        "addrs_two": [
            "deadbeef" * 5 + "@1.2.3.4:26656",
            "0123456789abcdef" * 2 + "01234567@[2607:f8b0::1]:1",
        ],
    }
    for c in json.loads((root / "p2p/go-vectors.json").read_text())["pex"]:
        assert encode(samples[c["name"]]).hex() == c["bytes"]
    many = [f"{i:040x}@127.0.0.1:26656" for i in range(1600)]
    capped = encode(many)
    assert len(capped) < 64000
    count = len(list(fields(next(fields(capped))[1])))
    assert count == 57600 // len(next(fields(encode([many[0]])))[1])
    assert capped == encode(many[:count])
    print("PEX vectors and address size cap matched")


@contextmanager
def seed(command, data):
    with TemporaryFile() as source:
        source.write(data)
        source.seek(0)
        with Popen(command, stdin=source, stdout=PIPE, stderr=PIPE) as proc:
            try:
                addr = proc.stdout.readline().decode().strip()
                assert addr, proc.stderr.read()
                yield addr
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)


def read_book(raw):
    with NamedTemporaryFile() as fp:
        fp.write(raw)
        fp.flush()
        expected = check_output([RUST, "book", fp.name]).splitlines()
    got = check_output([exe, "peer-book"], input=raw).splitlines()
    assert sorted(got) == sorted(expected)
    return got


def book_selection():
    go = json.loads((root / "p2p/go-vectors.json").read_text())["files"][
        "addrbook_json"
    ].encode()
    assert len(read_book(go)) == 5
    data = json.loads(go)
    # Public fixture addresses are visible offline and filtered by a local seed.
    for i in range(200):
        entry = dict(
            data["addrs"][0],
            addr={"id": f"{i:040x}", "ip": "127.0.0.1", "port": 8000 + i},
            bucket_type=1 if i < 100 else 2,
        )
        data["addrs"].append(entry)
    raw = json.dumps(data).encode()
    assert len(read_book(raw)) == 205
    with seed([exe, "peer-seed", CHAIN, "0"], raw) as addr:
        for _ in range(3):
            result = check_output(
                [exe, "peer-discover", CHAIN, addr], timeout=10
            ).splitlines()
            assert len(set(result)) == 46
            assert sum(int(x.split(b"@")[0], 16) < 100 for x in result) == 14
            assert all(b"@127.0.0.1:" in x for x in result)
    print("Go and Rust address books and biased selection matched")


def check(peers):
    data = "".join(p + "\n" for p in peers).encode()

    def discover(addr):
        return check_output([exe, "peer-discover", CHAIN, addr], timeout=10)

    with seed([exe, "peer-seed", CHAIN, "0"], data) as addr:
        assert discover(addr) == data
        book = check_output([exe, "peer-discover-book", CHAIN, addr], timeout=10)
        saved = read_book(book)
        assert set(saved) <= set(data.splitlines())
        assert len(saved) == min(65, len(peers))
        for entry in json.loads(book)["addrs"]:
            assert entry["src"]["id"] == addr.split("@")[0]
            assert entry["bucket_type"] == 1 and entry["attempts"] == 0
            assert 0 <= entry["buckets"][0] < 256
        with seed([exe, "peer-seed", CHAIN, "0"], book) as restored:
            chosen = discover(restored).splitlines()
            assert len(chosen) == min(32, len(saved))
            assert set(chosen) <= set(saved)
        assert check_output(
            [RUST, CHAIN, addr, "pex"], input=data, timeout=10
        ) == encode(peers)
        for network, host in [
            ("other", addr),
            (CHAIN, "0" * 40 + "@" + addr.split("@")[1]),
        ]:
            result = run(
                [exe, "peer-discover", network, host],
                check=False,
                capture_output=True,
                timeout=10,
            )
            assert result.returncode == 2 and not result.stdout
        assert discover(addr) == data
    extra = (
        data + (data if len(peers) < 100 else b"") + b"f" * 40 + b"@192.0.2.1:26656\n"
    )
    with seed([RUST, CHAIN, "serve", "pex"], extra) as addr:
        assert discover(addr) == data
    print(len(peers), "loopback candidates matched in both directions")


if __name__ == "__main__":
    vectors()
    book_selection()
    check([])
    check(["a" * 40 + "@127.0.0.1:1234", "b" * 40 + "@[::1]:1234"])
    check([f"{i:040x}@127.0.0.1:{10000 + i}" for i in range(250)])
