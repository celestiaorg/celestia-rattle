"""Compare complete devnets without feeding any reference state into Rattle."""
from contextlib import ExitStack
from pathlib import Path
import os
import select
import socket
import tempfile
import json
import sys
import subprocess

from protocol import fields, frame, frames, oracle, msg, read_uint
from signed_check import TARGET
from signed_replay import ROOT, values

NETWORKS = ("empty", "v9-empty", "blob", "v9-blob", "comet-queries", "vesting", "v9-vesting",
            "staking", "v9-staking", "cli", "staking-lifecycle", "evidence", "gov", "v9-gov", "consensus", "v9-exec",
            "authz-feegrant", "v9-authz-feegrant", "utf8", "v9-utf8",
            "v9-upgrade", "v9-upgrade-boundary", "upgrade", "fibre", "hyperlane", "v9-hyperlane",
            "zkism-forwarding", "v9-zkism-forwarding", "ibc", "v9-ibc", "ibc-edge", "ibc-upgrades")


def tcp_replies(records, command=("abci-signed-tcp",), journal=None, restart=True):
    """Use separate ABCI connections and reopen the journal after a commit."""
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        def start():
            process = stack.enter_context(subprocess.Popen(
                [TARGET / "celestia-signed", *command, "0", journal or Path(tmp) / "wal"],
                stdout=subprocess.PIPE))
            stack.callback(process.terminate)
            assert select.select([process.stdout], [], [], 15)[0]
            host, port = process.stdout.readline().decode().strip().split(":")
            assert host == "127.0.0.1"
            channels = {}
            def exchange(req):
                kind, _ = next(fields(req))
                role = {3: "info", 6: "query", 8: "mempool"}.get(kind, "consensus")
                if role not in channels:
                    sock = stack.enter_context(socket.create_connection((host, int(port)), timeout=30))
                    channels[role] = (sock, stack.enter_context(sock.makefile("rb")))
                sock, stream = channels[role]
                sock.sendall(frame(req))
                size = read_uint(ord(stream.read(1)) for _ in range(10))
                reply = stream.read(size)
                assert len(reply) == size
                return reply
            return exchange
        exchange = start()
        restarted = not restart
        for req, _, _ in records:
            yield exchange(req)
            if not restarted and next(fields(req))[0] == 11:
                info = exchange(msg(3))
                stack.close()
                exchange = start()
                assert exchange(msg(3)) == info
                restarted = True
        assert restarted


def restart_reference(records):
    """Reopen the SDK at the same boundary for header-sensitive requests."""
    first, second = [i for i, (req, _, _) in enumerate(records)
                     if next(fields(req))[0] == 11][:2]
    if not any(next(fields(req))[0] in (6, 8) for req, _, _ in records[first+1:second]):
        return records
    chain = next(dict(fields(body))[2] for req, _, _ in records
                 for tag, body in fields(req) if tag == 5)
    with tempfile.TemporaryDirectory() as tmp:
        def batch(rows):
            data = b"".join(frame(req) for req, _, _ in rows)
            it = frames(subprocess.check_output(
                [TARGET / "oracle", "--sync-chain=" + chain.decode()], input=data,
                env=dict(os.environ, ORACLE_SNAPSHOT_HOME=tmp)))
            return list(zip(it, it, it, strict=True))
        reopened = batch(records[:first+1]) + batch(records[first+1:second+1])
    for (req, reply, _), (original, want, _) in zip(reopened, records[:second+1], strict=True):
        assert req == original
        if next(fields(req))[0] not in (6, 8):
            assert reply == want
    return reopened + records[second+1:]


def run(net, tcp=False):
    path = ROOT / net / "abci.rec"
    records = oracle(path.read_bytes(), True)
    if tcp:
        records = restart_reference(records)
        replies = tcp_replies(records)
    else:
        requests = b"".join(frame(req) for req, _, _ in records)
        replies = frames(subprocess.check_output(
            [TARGET / "celestia-signed", "abci-signed-latest"], input=requests
        ))
    commits = transactions = 0
    for i, ((req, want, _), got) in enumerate(zip(records, replies, strict=True)):
        kind, _ = next(fields(req))
        if got != want:
            offset = next((n for n, (x, y) in enumerate(zip(got, want)) if x != y),
                          min(len(got), len(want)))
            raise AssertionError((net, i, kind, commits, offset,
                                  got[offset:offset+48], want[offset:offset+48]))
        if kind == 20:
            tag, result = next(fields(got))
            if tag == 21:
                transactions += len(values(result, 2))
        commits += kind == 11
    assert commits == json.loads(path.with_name("meta.json").read_text())["committed_heights"]
    print(f"{net}: {commits} commits, {transactions} transaction results, {len(records)} replies")


if __name__ == "__main__":
    tcp = sys.argv[1:2] == ["--tcp"]
    for network in sys.argv[1 + int(tcp):] or NETWORKS:
        run(network, tcp)
