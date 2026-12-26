"""CAT gossip relays through independent live CheckTx pools."""

from pathlib import Path
from subprocess import check_output, Popen, PIPE
import json
from select import select
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from contextlib import contextmanager
from follow_peer import node, rpc
from observer_stream import exchange, receive
from protocol import fields, frame, frames, msg
from solo import check


def tx(row):
    events = [dict(fields(v)) for k, v in fields(row) if k == 8]
    block = b"".join(dict(fields(e[5]))[2] for e in events if 5 in e)
    return dict(fields(dict(fields(block))[2]))[1]


def pending(proc):
    block = exchange(proc, msg(4), 3)[-1]
    return [v for k, v in fields(dict(fields(block))[2]) if k == 1]


def connected(proc):
    return int(json.loads(rpc(proc.http, None, "/net_info"))["result"]["n_peers"])


def wait(proc, want):
    deadline = monotonic() + 10
    while True:
        got = pending(proc)
        if got == want:
            return
        assert monotonic() < deadline, (list(map(len, got)), list(map(len, want)))
        sleep(0.1)


@contextmanager
def start(log, init, first, *args):
    log.write_bytes(frame(init) + frame(first))
    with node(log, init, "--cat-port=0", *args) as (server, http):
        addr = server.stderr.readline().strip().decode()
        assert "@127.0.0.1:" in addr, addr
        receive(server)
        server.http = http[0].split(":")
        yield server, addr


@contextmanager
def source(chain, addr, mode, data):
    with Popen(
        ["target/peer_oracle", chain, addr, mode], stdin=PIPE, stdout=PIPE
    ) as proc:
        try:
            proc.stdin.write(data)
            proc.stdin.close()
            assert select([proc.stdout], [], [], 6)[0], mode
            expected = b"requested" if mode == "hold" else b"queued"
            assert proc.stdout.readline().strip() == expected, mode
            yield proc
        finally:
            proc.kill()


def reassign(path, init, first, chain, wire, notices, tx, timeout):
    with start(path, init, first) as (node, addr):
        data = wire + notices[0]
        with (
            source(chain, addr, "hold", data) as stalled,
            source(chain, addr, "backup", data) as backup,
        ):
            started = monotonic()
            if not timeout:
                stalled.kill()
            assert backup.wait(timeout=68 if timeout else 5) == 0
            if timeout:
                assert monotonic() - started >= 57
            wait(node, [tx])
    print(
        "One request shared across two Rust peers, reassigned after",
        "timeout" if timeout else "disconnect",
    )


def sticky(path, init, first, chain, wire, notices, a, b):
    notice = dict(fields(next(frames(notices[0]))))[2]
    signer = dict(fields(notice))[3]
    with start(path, init, first) as (node, addr):
        peers = {}
        try:
            for _ in range(16):
                proc = Popen(
                    ["target/peer_oracle", chain, addr, "sticky"],
                    stdin=PIPE,
                    stdout=PIPE,
                )
                peers[proc] = None
                assert select([proc.stdout], [], [], 6)[0]
                peer_id = proc.stdout.readline().strip()
                assert len(peer_id) == 40
                peers[proc] = peer_id
            # A peer has its ID before the node has registered the peer.
            deadline = monotonic() + 10
            while (count := connected(node)) != 16:
                assert monotonic() < deadline, count
                sleep(0.05)
            for proc in peers:
                proc.stdin.write(wire + frame(signer))
                proc.stdin.close()
            exchange(node, msg(2, a))
            exchange(node, msg(2, b))
            results = []
            for proc, peer_id in peers.items():
                assert proc.wait(timeout=7) == 0
                score, count = map(int, proc.stdout.readline().split())
                results.append((-score, peer_id, count))
            assert [n for _, _, n in sorted(results)] == [2] * 15 + [0], results
        finally:
            for proc in peers:
                proc.kill()
                proc.wait()
    print("Both announcements reached the same 15 of 16 peers selected by celestia-rs")


def relay(path):
    init, first, second, third, *_ = frames((path / "log").read_bytes())
    a, b = map(tx, (second, third))
    with (
        start(path / "one", init, first) as (one, addr),
        start(path / "two", init, first, f"--cat-peer={addr}") as (two, other),
        start(path / "three", init, first, f"--cat-peer={other}") as (three, _),
    ):
        exchange(one, msg(2, a))
        wait(one, [a])
        wait(three, [a])
        exchange(three, msg(2, b))
        wait(three, [a, b])
        wait(one, [a, b])
        chain = dict(fields(next(fields(init))[1]))[2]
        wire = frame(a) + frame(b)
        seen = check_output(
            ["target/peer_oracle", chain, addr, "pull"], input=wire, timeout=12
        )
        notices = [frame(msg(2, raw)) for k, raw in fields(seen) if k == 2]
        assert len(notices) == 2
        sticky(path / "sticky", init, first, chain, wire, notices, a, b)
        reassign(path / "alternate", init, first, chain, wire, notices, a, False)
        if "--timeout" in sys.argv:
            reassign(path / "timeout", init, first, chain, wire, notices, a, True)
        with start(path / "rust", init, first) as (fourth, listener):
            check_output(
                ["target/peer_oracle", chain, listener, "announce"],
                input=wire + b"".join(notices),
                timeout=12,
            )
            wait(fourth, [a, b])
        print(
            "Rust CAT peer matched both keys, requested bytes and out-of-order sequence handling"
        )
        for p in [one, two, three]:
            exchange(p, second, 3)
            wait(p, [b])
            exchange(p, third, 3)
            wait(p, [])
        print(
            "Signed transfer and blob propagated both ways through three CheckTx pools and cleared after commits"
        )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        check(path, 2)
        relay(path)
