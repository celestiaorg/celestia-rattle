"""Dial a Rattle archive with celestia-rs Transport and MConnection."""

from pathlib import Path
from subprocess import PIPE, Popen, check_output, run
from tempfile import TemporaryDirectory
from rpc_chain import fixture, exe
from protocol import fields, frame, frames, msg, num


def check(net, path):
    init, data = fixture(net)
    chain = dict(fields(next(fields(next(frames(init))))[1]))[2]
    n = len(list(frames(data))) // 2
    blocks = next(frames(check_output([exe, "import-blocks"], input=init + data)))
    path.write_bytes(blocks)
    requests = frame(msg(4)) + b"".join(frame(msg(1, num(1, h))) for h in range(n + 2))
    want = check_output([exe, "sync-serve"], input=frame(blocks) + requests)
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
        finally:
            server.kill()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for net in ["staking", "blob", "ibc"]:
            check(net, Path(tmp) / net)
