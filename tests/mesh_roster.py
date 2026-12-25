"""Pin one authenticated round endpoint per local validator."""

from contextlib import ExitStack
from socket import socket
from random import sample
from subprocess import check_output

from commit_vectors import exe


def roster(path, active, ring=False, line=False):
    hosts = {}
    lines = []
    with ExitStack() as stack:
        for home, _ in active:
            listener = stack.enter_context(socket())
            # Stay outside the Linux ephemeral range used by the HTTP
            # listeners and outbound sockets started before the mesh.
            for port in sample(range(16000, 30000), 100):
                try:
                    listener.bind(("127.0.0.1", port))
                    break
                except OSError:
                    continue
            else:
                raise RuntimeError("no free mesh port")
            port = listener.getsockname()[1]
            peer = check_output([exe, "round-id", home]).decode().strip()
            assert len(peer) == 40
            lines.append(f"{peer}@127.0.0.1:{port}")
            hosts[home] = [
                f"--round-port={port}",
                f"--home={home}",
                f"--round-mesh={path}",
                "--round-start-ms=10000",
                "--round-timeout-ms=8000",
            ]
    path.write_text("\n".join(reversed(lines)) + "\n")
    if ring or line:
        # Opposite validators must learn each other's signed proposal
        # and votes through one of their two common neighbors.
        assert len(lines) == 4
        for i, (home, _) in enumerate(active):
            local = path.with_name(f"neighbors-{i}")
            neighbors = [
                lines[j % 4] for j in (i - 1, i, i + 1) if not line or 0 <= j < 4
            ]
            local.write_text("\n".join(neighbors) + "\n")
            hosts[home][2] = f"--round-mesh={local}"
    return hosts
