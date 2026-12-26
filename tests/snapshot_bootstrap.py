"""Compare a verified state-sync checkpoint and both Celestia node stores."""

import json
import sys
from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from peer_exchange import seed
from protocol import fields, frame, frames, msg, num
from rpc_chain import exe, fixture
from snapshots import serve

ORACLE = "target/nodestore_oracle"


def field(raw, k):
    return dict(fields(raw))[k]


def compare_archive(tmp, chain, raw, stores, new, h, target):
    partial = [
        new,
        Path(tmp) / "partial-blocks",
        Path(tmp) / "partial-state",
        f"--snapshot-chain={chain}",
    ]
    partial[1].write_bytes(stores[2])
    partial[2].write_bytes(stores[1])
    full = [Path(tmp) / name for name in ("full-app", "full-blocks", "full-state")]
    blocks, state, journal = frames(check_output([exe, "import-blocks"], input=raw))
    for p, data in zip(full, (journal, blocks, state), strict=True):
        p.write_bytes(data)
    requests = [b"/abci_info"]
    for i in range(h + 1, target + 1):
        for method in (
            "block",
            "block_results",
            "validators",
            "consensus_params",
            "commit",
            "signed_block",
        ):
            requests.append(f"/{method}?height={i}".encode())
        requests.append(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": i,
                    "method": "abci_query",
                    "params": {
                        "path": "/cosmos.bank.v1beta1.Query/Params",
                        "height": str(i),
                        "data": "",
                        "prove": False,
                    },
                }
            ).encode()
        )

    def query(args, reqs):
        return list(
            frames(check_output([exe, "rpc", *args], input=b"".join(map(frame, reqs))))
        )

    for req, a, b in zip(
        requests, query(partial, requests), query(full, requests), strict=True
    ):
        assert a == b and "result" in json.loads(a), (req, a[:120], b[:120])
    missing, search = query(
        partial,
        [f"/block?height={h}".encode(), b"/block_search?query=%22block.height%3E0%22"],
    )
    assert "error" in json.loads(missing), missing[:120]
    assert int(json.loads(search)["result"]["total_count"]) == target - h
    bad = run(
        [exe, "rpc", new, "--snapshot-chain=wrong"],
        check=False,
        input=b"",
        capture_output=True,
    )
    assert bad.returncode == 2
    from rest import request

    body = b"".join(
        frame(request("/cosmos/bank/v1beta1/params", height=i))
        for i in range(h, target + 1)
    )
    recovered = check_output([exe, "rest", new, partial[-1]], input=body)
    assert recovered == check_output([exe, "rest", full[0]], input=body)
    assert all(field(reply, 1) == 200 for reply in frames(recovered))
    if "--grpc" in sys.argv:
        from subprocess import PIPE, Popen

        import grpc

        def read(args):
            with Popen([exe, "grpc", *args[:3], "0", *args[3:]], stdout=PIPE) as proc:
                try:
                    addr = proc.stdout.readline().decode().strip()
                    assert addr.startswith("127.0.0.1:")
                    with grpc.insecure_channel(addr) as conn:
                        bank = conn.unary_unary("/cosmos.bank.v1beta1.Query/Params")
                        block = conn.unary_unary("/tendermint.rpc.grpc.BlockAPI/Commit")
                        return [
                            (
                                bank(
                                    b"",
                                    metadata=(("x-cosmos-block-height", str(i)),),
                                    timeout=5,
                                ),
                                block(num(1, i), timeout=5),
                            )
                            for i in range(h + 1, target + 1)
                        ]
                finally:
                    proc.terminate()

        assert read(partial) == read(full)


def observer(tmp, chain, pinned, dest, source, request, target, stores, four, seven):
    from http.client import HTTPConnection
    from subprocess import PIPE, Popen

    from observer_stream import exchange

    log = Path(tmp) / "observer"
    flag = f"--checkpoint={chain}/{pinned}/{dest}"
    cmd = [exe, "observe-stream", log, flag]
    with seed([exe, "sync-listen", source, "0"], b"") as addr:
        result = check_output(
            [*cmd, f"--sync-from={addr}/{target}"],
            input=request + frame(msg(1, msg(3))),
            timeout=30,
        )
    initial, tip = frames(result)
    assert field(field(initial, 4), 4) == 3
    assert field(field(tip, 4), 4) == target
    assert field(field(tip, 4), 5) == field(stores[0], 13)
    saved = log.read_bytes()
    export = [exe, "checkpoint-store", chain, pinned, dest, log]
    archive = check_output(export, input=request, timeout=30)
    assert list(frames(archive)) == [*stores, (Path(tmp) / "continued").read_bytes()]
    broken = Path(tmp) / "broken"
    for invalid in (frame(msg(15, b"other")) + saved, saved[:-1], saved + saved):
        broken.write_bytes(invalid)
        fail = run(
            [*export[:-1], broken], input=request, capture_output=True, timeout=15
        )
        assert fail.returncode == 2 and not fail.stdout, fail.stderr
    followed = Path(tmp) / "followed"
    with seed([exe, "sync-listen", source, "0"], b"") as addr:
        check_output(
            [
                exe,
                "observe-http",
                "0",
                followed,
                flag,
                f"--follow={addr}",
                f"--stop-height={target}",
            ],
            input=request,
            stderr=PIPE,
            timeout=30,
        )
    assert followed.read_bytes() == saved
    with Popen(
        [
            exe,
            "observe-http",
            "0",
            log,
            flag,
            "--sync-port=0",
            "--snapshot-port=0",
            "--snapshot-interval=2",
            "--snapshot-keep-recent=3",
            f"--home={tmp}",
        ],
        stdin=PIPE,
        stdout=PIPE,
        stderr=PIPE,
        bufsize=0,
    ) as proc:
        try:
            assert exchange(proc, next(frames(request))) == [initial]
            addr = proc.stderr.readline().strip().decode()
            assert addr.startswith("127.0.0.1:"), addr
            client = HTTPConnection(addr, timeout=5)
            try:
                for height in (4, target):
                    client.request("GET", f"/block?height={height}")
                    data = json.loads(client.getresponse().read())
                    assert int(data["result"]["block"]["header"]["height"]) == height
            finally:
                client.close()
            blocks = proc.stderr.readline().strip().decode()
            snapshots = proc.stderr.readline().strip().decode()
            assert "@127.0.0.1:" in blocks and "@127.0.0.1:" in snapshots, (
                blocks,
                snapshots,
            )
            saved_at = Path(tmp) / "data" / "snapshots"
            end = monotonic() + 20
            while sorted(p.name for p in saved_at.iterdir()) != ["4", "6", "8"]:
                assert monotonic() < end, list(saved_at.iterdir())
                sleep(0.05)
            sleep(0.1)
            client = HTTPConnection(addr, timeout=5)
            client.request("GET", "/header?height=6")
            stamp = json.loads(client.getresponse().read())["result"]["header"]["time"]
            client.close()
            # Pin the header from the independent recording, then use only
            # this observer's public interfaces to restore a second node.
            seed_request = check_output(
                [
                    exe,
                    "snapshot-request",
                    chain,
                    four,
                    addr,
                    "4",
                    "3600000000000",
                    "30000000000",
                    stamp,
                ],
                timeout=10,
            )
            journal = Path(tmp) / "replica-app"
            check_output(
                [exe, "snapshot-bootstrap", chain, four, snapshots, journal],
                input=seed_request,
                timeout=15,
            )
            replica = Path(tmp) / "replica-log"
            sync = [
                exe,
                "observe-stream",
                replica,
                f"--checkpoint={chain}/{four}/{journal}",
                f"--sync-from={blocks}/7",
            ]
            response = check_output(
                sync, input=seed_request + frame(msg(1, msg(3))), timeout=30
            )
            auto_app = Path(tmp) / "auto-app"
            auto_log = Path(tmp) / "auto-log"
            cmd = [
                exe,
                "observe-stream",
                auto_log,
                f"--checkpoint={chain}/{four}/{auto_app}",
                # Recorded fixtures require a long test-only trust period.
                f"--checkpoint-rpc={addr}/4/315360000000000000/30000000000",
                f"--snapshot-from={snapshots}",
                f"--sync-from={blocks}/7",
            ]
            expired = cmd.copy()
            expired[4] = f"--checkpoint-rpc={addr}/4/1/30000000000"
            failure = run(expired, input=b"", capture_output=True, timeout=10)
            assert failure.returncode == 2, failure.stderr
            assert not auto_app.exists() and not auto_log.exists()
            info = frame(msg(1, msg(3)))
            assert check_output(cmd, input=info, timeout=30) == response
            before = auto_log.read_bytes(), auto_app.read_bytes()
            assert (
                check_output(
                    cmd[:5] + ["--snapshot-from=unused"], input=info, timeout=15
                )
                == response
            )
            assert (
                check_output(cmd[:4], input=seed_request + info, timeout=15) == response
            )
            assert before == (auto_log.read_bytes(), auto_app.read_bytes())
            first, last = frames(response)
            assert field(field(first, 4), 4) == 4
            assert field(field(last, 4), 4) == 7 and field(field(last, 4), 5) == seven
            assert exchange(proc, msg(1, msg(3))) == [tip]
        finally:
            proc.terminate()
    assert log.read_bytes() == saved


def go_checkpoint(net, chain, pinned, expected):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    from rpc import http_cases

    cases = {
        path: body
        for path, body, status, _ in http_cases(
            net, {"signed_block", "consensus_params"}
        )
        if status == 200
    }

    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            raw = cases[self.path.encode()]
            if (
                getattr(self.server, "change_priority", False)
                and self.path == "/signed_block?height=2"
            ):
                body = json.loads(raw)
                member = body["result"]["validator_set"]["validators"][0]
                member["proposer_priority"] = str(int(member["proposer_priority"]) + 1)
                raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for i in range(0, len(raw), 311):
                part = raw[i : i + 311]
                self.wfile.write(f"{len(part):x}\r\n".encode() + part + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")

    stamp = json.loads(cases[b"/signed_block?height=3"])["result"]["header"]["time"]
    with HTTPServer(("127.0.0.1", 0), Fixture) as server:
        worker = Thread(target=server.serve_forever, args=(0.05,))
        worker.start()
        try:
            addr = f"127.0.0.1:{server.server_port}"
            data = check_output(
                [
                    exe,
                    "snapshot-request",
                    chain,
                    pinned,
                    addr,
                    "1",
                    "3600000000000",
                    "30000000000",
                    stamp,
                ],
                timeout=10,
            )
            assert (
                check_output([exe, "snapshot-state", chain, pinned], input=data)
                == expected
            )
            with HTTPServer(("127.0.0.1", 0), Fixture) as witness:
                worker2 = Thread(target=witness.serve_forever, args=(0.05,))
                worker2.start()
                try:
                    other = f"127.0.0.1:{witness.server_port}"
                    cmd = [
                        exe,
                        "snapshot-request",
                        chain,
                        pinned,
                        f"{addr},{other}",
                        "1",
                        "3600000000000",
                        "30000000000",
                        stamp,
                    ]
                    assert check_output(cmd, timeout=10) == data
                    witness.change_priority = True
                    failure = run(cmd, capture_output=True, timeout=10)
                    assert failure.returncode == 2 and not failure.stdout
                    assert b"providers disagree" in failure.stderr, failure.stderr
                    cmd[4] = f"{addr},{addr}"
                    failure = run(cmd, capture_output=True, timeout=10)
                    assert failure.returncode == 2 and b"distinct" in failure.stderr
                finally:
                    witness.shutdown()
                    worker2.join()
        finally:
            server.shutdown()
            worker.join()


def check(net):
    init, blocks = fixture(net)
    initial = next(frames(init))
    chain = field(field(initial, 5), 2).decode()
    pairs_iter = frames(blocks)
    pairs = list(zip(pairs_iter, pairs_iter))[:9]
    raw = init + b"".join(frame(b) + frame(c) for b, c in pairs)
    results = list(frames(check_output([exe, "apply-blocks"], input=raw)))
    state_input = frame(field(initial, 5)) + frame(field(results[0], 6))
    for (block, commit), reply in zip(pairs, results[2::3], strict=True):
        state_input += (
            frame(field(commit, 3)) + frame(field(block, 1)) + frame(field(reply, 21))
        )
    states = list(frames(check_output([ORACLE, "--state"], input=state_input)))
    records = []
    lights = []
    for (b, c), s in zip(pairs, states[:-1], strict=True):
        vals = field(s, 7)
        records.append(msg(1, b) + msg(2, vals) + msg(3, c))
        lights.append(msg(1, msg(1, field(b, 1)) + msg(2, c)) + msg(2, vals))
    requests = frames(check_output([ORACLE], input=b"".join(map(frame, records))))
    calls = [initial]
    for p, f in zip(requests, requests):
        calls.extend([p, f, msg(11)])
    for h in (1, 3, 6):
        cp = field(states[h], 10)
        ref = b"".join(map(frame, records[h - 1 : h + 2])) + frame(cp)
        expected = check_output([ORACLE, "--snapshot-state"], input=ref)
        now = field(field(pairs[h + 1][0], 1), 4)
        pinned = field(field(pairs[h - 1][1], 3), 1).hex()

        def request(
            period=3600_000_000_000, params=cp, window=lights[h - 1 : h + 2], stamp=now
        ):
            return frame(
                b"".join(msg(i, b) for i, b in enumerate(window, 1))
                + msg(4, params)
                + num(5, period)
                + msg(6, stamp)
                + num(7, 30_000_000_000)
            )

        cmd = [exe, "snapshot-state", chain, pinned]
        got = check_output(cmd, input=request())
        assert got == expected, [
            (k, len(v), len(field(next(frames(expected)), k)))
            for k, v in fields(next(frames(got)))
            if v != field(next(frames(expected)), k)
        ]
        for args, data in [
            (cmd, request(1)),
            (cmd, request(params=b"")),
            (cmd, request(window=lights[h - 1 : h + 1] + [lights[h]])),
            (cmd[:-1] + ["00" * 32], request()),
        ]:
            bad = run(args, input=data, capture_output=True, check=False)
            assert bad.returncode == 2 and not bad.stdout
        if h == 1 and "--offline" not in sys.argv:
            go_checkpoint(net, chain, pinned, expected)
        if h == 3 and "--offline" not in sys.argv:
            with TemporaryDirectory() as tmp:
                src = Path(tmp) / "source"
                dest = Path(tmp) / "destination"
                start = 3 * h + 1
                assert serve(chain, calls[:start], src) == results[:start]
                with seed([exe, "snapshot-listen", chain, src, "0"], b"") as addr:
                    remote = [exe, "snapshot-bootstrap", chain, pinned, addr, dest]
                    # The consensus hash only covers block limits. Check
                    # vote extension settings against the restored keeper.
                    mismatch = b"".join(
                        msg(k, v) for k, v in fields(cp) if k != 5
                    ) + msg(5, num(1, 999999))
                    bad = run(
                        remote,
                        input=request(params=mismatch),
                        capture_output=True,
                        check=False,
                        timeout=30,
                    )
                    assert bad.returncode == 2 and not dest.exists(), bad.stderr
                    assert b"restored consensus parameters differ" in bad.stderr, (
                        bad.stderr
                    )
                    assert check_output(remote, input=request(), timeout=30) == expected
                source = Path(tmp) / "blocks"
                source.write_bytes(
                    next(frames(check_output([exe, "import-blocks"], input=raw)))
                )
                target = 8
                checkpoint = dest.read_bytes()
                with seed([exe, "sync-listen", source, "0"], b"") as addr:
                    cmd = [
                        exe,
                        "snapshot-catchup",
                        chain,
                        pinned,
                        addr,
                        dest,
                        str(target),
                    ]
                    updated = check_output(cmd, input=request(), timeout=30)
                assert dest.read_bytes() == checkpoint
                continued = ref
                for i in range(h, target):
                    block = pairs[i][0]
                    commit = field(pairs[i + 1][0], 4)
                    result = field(results[3 * i + 2], 21)
                    continued += frame(
                        msg(1, block)
                        + msg(2, field(states[i], 7))
                        + msg(3, commit)
                        + msg(8, result)
                    )
                expected_after = check_output(
                    [ORACLE, "--snapshot-state"], input=continued
                )
                *stores, journal = frames(updated)
                assert b"".join(map(frame, stores)) == expected_after, [
                    (len(a), len(b)) for a, b in zip(stores, frames(expected_after))
                ]
                new = Path(tmp) / "continued"
                new.write_bytes(journal)
                compare_archive(
                    tmp,
                    chain,
                    init + b"".join(frame(b) + frame(c) for b, c in pairs[:target]),
                    stores,
                    new,
                    h,
                    target,
                )
                with seed(
                    [
                        exe,
                        "rpc-http",
                        Path(tmp) / "full-app",
                        "0",
                        Path(tmp) / "full-blocks",
                        Path(tmp) / "full-state",
                    ],
                    b"",
                ) as rpc:
                    from http.client import HTTPConnection

                    client = HTTPConnection(rpc, timeout=5)
                    client.request("GET", f"/header?height={h + 2}")
                    stamp = json.loads(client.getresponse().read())["result"]["header"][
                        "time"
                    ]
                    client.close()
                    get = [
                        exe,
                        "snapshot-request",
                        chain,
                        pinned,
                        rpc,
                        str(h),
                        "3600000000000",
                        "30000000000",
                        stamp,
                    ]
                    fetched = check_output(get, timeout=10)
                    assert (
                        check_output(
                            [exe, "snapshot-state", chain, pinned], input=fetched
                        )
                        == expected
                    )
                    for idx, wrong in [(3, "00" * 32), (-1, "2099-01-01T00:00:00Z")]:
                        malformed = get.copy()
                        malformed[idx] = wrong
                        failure = run(
                            malformed, timeout=10, check=False, capture_output=True
                        )
                        assert failure.returncode == 2 and not failure.stdout
                observer(
                    tmp,
                    chain,
                    pinned,
                    dest,
                    source,
                    request(),
                    target,
                    stores,
                    field(field(pairs[3][1], 3), 1).hex(),
                    field(states[7], 13),
                )
                cursor = 3 * target + 1
                assert serve(chain, calls[cursor:], new) == results[cursor:]
                assert serve(chain, calls[start:], dest) == results[start:]
    print(
        net, "trusted heights 1, 3, 6 matched state, validator indexes and seen commit"
    )


if __name__ == "__main__":
    for net in ("staking", "blob", "ibc"):
        check(net)
