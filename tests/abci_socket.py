"""Only the malformed ABCI connection closes, without advancing the journal."""

import socket
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history
from socket_check import request


def run():
    init, block, commit = history("empty")[:3]
    qs = [init, block, commit, msg(3)]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, qs)))]
    invalid = [
        num(11, 1),
        msg(20, num(5, 1) + msg(6, num(2, 1000000000))),
        msg(20, msg(2, msg(2, num(1, 7)))),
        msg(20, msg(20, msg(4, num(1, 253402300800)))),
        msg(5, msg(3, msg(2, msg(2, num(1, 10**10))))),
        msg(8, msg(2, b"bad")),
        msg(6, num(2, 1)),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "wal"
        with ExitStack() as stack:
            server = stack.enter_context(
                subprocess.Popen(
                    ["target/celestia-signed", "abci-signed-tcp", "0", path],
                    stdout=subprocess.PIPE,
                )
            )
            stack.callback(server.terminate)
            host, port = server.stdout.readline().strip().decode().split(":")
            addr = host, int(port)
            live = stack.enter_context(socket.create_connection(addr, timeout=5))
            assert request(live, init) == expected[0]
            before = request(live, msg(3))
            for q in invalid:
                with socket.create_connection(addr, timeout=5) as other:
                    other.sendall(frame(q))
                    assert other.recv(1) == b"", q[:15]
                assert request(live, msg(3)) == before
            assert request(live, block) == expected[1]
            assert request(live, commit) == expected[2]
            assert request(live, msg(3)) == expected[3]
        assert execute([msg(3)], path) == expected[3:]
    print(len(invalid), "malformed peers rejected, surviving state and restart matched")


if __name__ == "__main__":
    run()
