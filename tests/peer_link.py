"""Dial a Rattle archive with celestia-rs Transport and MConnection."""

from pathlib import Path
from subprocess import PIPE, Popen, check_output, run
from tempfile import TemporaryDirectory, TemporaryFile
from contextlib import contextmanager
from rpc_chain import fixture, exe
from peer_exchange import seed
from protocol import fields, frame, frames, msg, num


def check(net, path):
    init, data = fixture(net)
    chain = dict(fields(next(fields(next(frames(init))))[1]))[2]
    n = len(list(frames(data))) // 2
    archive = check_output([exe, "import-blocks"], input=init + data)
    blocks = next(frames(archive))
    path.write_bytes(blocks)
    requests = frame(msg(4)) + b"".join(frame(msg(1, num(1, h))) for h in range(n + 2))
    want = check_output([exe, "sync-serve"], input=frame(blocks) + requests)
    status, absent, *replies = frames(want)
    replies.pop()
    target = n - 1
    stream = b"".join(map(frame, replies))
    expected = check_output([exe, "block-sync"], input=init + stream)

    def fetch(peer, goal=target, valid=True):
        got = run(
            [exe, "sync-fetch", peer, str(goal)],
            input=init,
            capture_output=True,
            timeout=120,
        )
        if valid:
            assert got.returncode == 0, got.stderr
            assert got.stdout == expected
        else:
            assert got.returncode == 2 and not got.stdout

    with Popen([exe, "sync-listen", path, "0"], stdout=PIPE) as server:
        try:
            addr = server.stdout.readline().strip()
            assert b"@127.0.0.1:" in addr, addr
            wrong = run(
                ["target/peer_oracle", b"other", addr],
                input=frame(msg(4)),
                capture_output=True,
                timeout=10,
            )
            assert wrong.returncode != 0 and not wrong.stdout
            got = check_output(
                ["target/peer_oracle", chain, addr], input=requests, timeout=90
            )
            assert got == want
            print(net, n + 3, "encrypted sync replies matched")
            fetch(b"0" * 40 + b"@" + addr.split(b"@")[1], valid=False)
            fetch(addr, n, False)
            fetch(addr)
            if net == "staking":
                identity, endpoint = addr.split(b"@")
                fake = b"0" * 40
                with seed(
                    [exe, "peer-seed", chain, "0"],
                    fake + b"@" + endpoint + b"\n" + addr + b"\n",
                ) as relay:

                    def resolve(key):
                        return key + b"@pex:" + relay.encode()

                    fetch(resolve(b"1" * 40), valid=False)
                    fetch(resolve(fake), valid=False)
                    fetch(resolve(identity))
            print(net, target, "authenticated Rattle blocks replayed")
        finally:
            server.kill()
    with rust_reactor(chain, archive) as addr:
        fetch(addr)
    print(net, target, "authenticated Rust reactor blocks replayed")


@contextmanager
def rust_reactor(chain, archive):
    with TemporaryFile() as data:
        data.write(archive)
        data.seek(0)
        with Popen(
            ["target/peer_oracle", chain, "serve"], stdin=data, stdout=PIPE
        ) as server:
            try:
                yield server.stdout.readline().strip().decode()
                assert server.wait(timeout=10) == 0
            finally:
                server.kill()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for net in ["staking", "blob", "ibc"]:
            check(net, Path(tmp) / net)
