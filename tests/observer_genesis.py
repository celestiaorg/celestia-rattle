"""Start from SDK genesis, serve current validator status and replay the log."""

import json
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from subprocess import PIPE, Popen, check_output, run
from tempfile import TemporaryDirectory

import grpc
from observer_stream import exchange, receive
from protocol import fields, frame, frames, msg
from rpc_chain import exe, fixture, root
from status_rpc import public_config


def check(addr, ch, pairs, h):
    def get(url):
        with closing(HTTPConnection(addr, timeout=5)) as conn:
            conn.request("GET", url)
            r = conn.getresponse()
            return json.loads(r.read())["result"]

    status = get("/status")
    res = ch.unary_unary("/tendermint.rpc.grpc.BlockAPI/Status")(b"", timeout=5)
    info = dict(fields(res))
    sync = dict(fields(info[2]))
    validator = dict(fields(info[3]))
    assert sync.get(3, 0) == int(status["sync_info"]["latest_block_height"]) == h
    assert sync.get(7, 0) == int(h > 0)
    if not h:
        for name in ("latest", "earliest"):
            assert status["sync_info"][name + "_block_time"] == "1970-01-01T00:00:00Z"
            assert status["sync_info"][name + "_block_hash"] == ""
        assert sync[4] == sync[8] == b""
        assert int(status["validator_info"]["voting_power"]) == validator.get(3, 0)
        return
    bid = dict(fields(dict(fields(pairs[h - 1][1]))[3]))[1]
    assert sync[1] == bid
    assert status["sync_info"]["latest_block_hash"] == bid.hex().upper()
    assert int(status["validator_info"]["voting_power"]) == validator.get(3, 0)
    assert status["validator_info"]["address"] == validator[1].hex().upper()
    assert get("/net_info")["listeners"] == ["Listener(@)"]


def test(name, tmp):
    path = root.parent / "rpccorpus" / name / "genesis.json"
    cfg = tmp / "public"
    log = tmp / name
    cfg.write_bytes(public_config(name))
    init, blocks = fixture(name)
    it = iter(frames(blocks))
    pairs = list(zip(it, it, strict=True))[:6]
    decisions = [msg(7, msg(1, b) + msg(2, c)) for b, c in pairs]
    expected = list(
        frames(
            check_output(
                [exe, "apply-blocks"],
                input=init + b"".join(frame(b) + frame(c) for b, c in pairs),
            )
        )
    )
    document = check_output(["target/rpc_oracle", "--genesis"], input=path.read_bytes())
    command = [
        exe,
        "observe-http",
        "0",
        f"--genesis={path}",
        f"--public-config={cfg}",
        "--grpc-port=0",
        log,
    ]
    for start, end in [(0, 3), (3, 6)]:
        with Popen(command, stdin=PIPE, stdout=PIPE, stderr=PIPE, bufsize=0) as proc:
            try:
                assert receive(proc) == expected[:1]
                addr = proc.stderr.readline().decode().strip()
                target = proc.stderr.readline().decode().strip()
                with closing(HTTPConnection(addr, timeout=5)) as http:
                    http.request("GET", "/genesis")
                    assert (
                        http.getresponse()
                        .read()
                        .endswith(b'{"genesis":' + document + b"}}")
                    )
                with grpc.insecure_channel(target) as ch:
                    check(addr, ch, pairs, start)
                    for i in range(start, end):
                        assert (
                            exchange(proc, decisions[i], 3)
                            == expected[1 + 3 * i : 4 + 3 * i]
                        )
                        check(addr, ch, pairs, i + 1)
            finally:
                proc.kill()
    assert log.read_bytes() == init + b"".join(map(frame, decisions))
    cfg.write_bytes(msg(1, msg(4, b"wrong-chain")))
    bad = run(command, input=b"", capture_output=True, check=False)
    assert bad.returncode == 2 and b"network does not match" in bad.stderr
    print(name, "six observed commits and status across restart")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for n in ["staking", "ibc", "blob"]:
            test(n, Path(tmp))
