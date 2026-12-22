"""Exercise the local signer against celestia-rs FilePv with temporary keys."""

from pathlib import Path
from subprocess import PIPE, Popen, check_output, run
from tempfile import TemporaryDirectory
from observer_stream import exchange
from protocol import fields, frame, frames, msg, num
from validator import exe, corpus, records

chain = corpus["chain_id"]


def request(raw):
    tag = 5 if dict(fields(raw))[1] == 32 else 3
    return msg(tag, msg(1, raw) + msg(2, chain.encode()))


def refused(cmd, data=b""):
    p = run(cmd, input=data, capture_output=True)
    assert p.returncode == 2 and not p.stdout, p.stderr


with TemporaryDirectory() as temp:
    path = Path(temp) / "node"
    create = [exe, "validator-init", path, chain]
    cmd = [exe, "validator-sign", path, chain]
    pub = check_output(create)
    assert len(pub) == 32 and (path / "key").stat().st_mode & 0o777 == 0o600
    refused(create)
    refused(cmd[:-1] + ["wrong"])
    ping = msg(7, b"")
    with Popen(cmd, stdin=PIPE, stdout=PIPE, bufsize=0) as p:
        assert exchange(p, ping) == [msg(8, b"")]
        refused(cmd)
        assert exchange(p, msg(1, msg(1, chain.encode()))) == [
            msg(2, msg(1, msg(1, pub)))
        ]
        assert (
            b"mismatch" in exchange(p, msg(3, msg(1, records[0]) + msg(2, b"bad")))[0]
        )
        assert b"disabled" in exchange(p, msg(9, b""))[0]
        p.stdin.close()
        assert p.wait() == 0
    seq = [request(x) for x in records]
    for h in range(1000, 1010):
        for r in range(2):
            pos = num(2, h) + num(3, r)
            bid = msg(1, b"a" * 32) + msg(2, num(1, 1) + msg(2, b"b" * 32))
            for t in (32, 1, 2):
                for i in range(4):
                    ts = num(1, h + i)
                    block = bid if i < 3 else bid.replace(b"a", b"c")
                    raw = num(1, t) + pos
                    if t == 32:
                        raw += num(4, 2**64 - 1) + msg(5, block) + msg(6, ts)
                    else:
                        raw += (
                            msg(4, block) + msg(5, ts) + msg(6, b"x" * 20) + num(7, 1)
                        )
                        if t == 2:
                            raw += msg(9, bytes([i]))
                    seq.append(request(raw))
    want = list(
        frames(
            check_output(
                ["target/privval_oracle", path / "key"], input=b"".join(map(frame, seq))
            )
        )
    )
    for i, (req, expected) in enumerate(zip(seq, want, strict=True)):
        got = check_output(cmd, input=frame(req))
        assert got == frame(expected), (i, got[:90], expected[:90])
    state = path / "state"
    before = state.read_bytes()
    pending = path / "pending"
    pending.mkdir()
    fresh = request(num(1, 1) + num(2, 1200) + msg(4, b""))
    refused(cmd, frame(fresh))
    assert state.read_bytes() == before
    pending.rmdir()
    pending.write_bytes(b"torn")
    assert check_output(cmd, input=frame(fresh)) and not pending.exists()
    before = state.read_bytes()
    for corrupt in (b"", before[:-1], before[:-1] + bytes([before[-1] ^ 1])):
        state.write_bytes(corrupt)
        refused(cmd)
    state.write_bytes(before)
    key = path / "key"
    key.chmod(0o644)
    refused(cmd)
    key.chmod(0o600)
    state.unlink()
    refused(cmd)
    print(
        len(seq),
        "FilePv replies matched across restarts and failed persistence released no signature",
    )
