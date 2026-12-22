"""One-validator chain from a fresh local key, including interrupted rounds."""

from hashlib import sha256
from pathlib import Path
from subprocess import run, check_output
from tempfile import TemporaryDirectory

from apply_chain import address, ec, encode, exe, genesis, history, sign, blobs, sample
from protocol import fields, frame, frames, msg, num, oracle


def check(path, activate):
    chain = dict(fields(next(fields(history("empty")[0]))[1]))[2]
    home = path / "validator"
    pub = check_output([exe, "validator-init", home, chain])
    addr = sha256(pub).digest()[:20]
    sender = ec.generate_private_key(ec.SECP256K1())
    a = address(sender)
    init, _, time = genesis(pub, a, addr)
    body = dict(fields(next(fields(init))[1]))
    cp = dict(fields(body[3]))
    cp[5] = num(1, activate)
    body[3] = encode(cp)
    init = msg(5, encode(body))
    val = msg(1, addr) + msg(2, msg(1, pub)) + num(3, 2)
    vals = msg(1, val) + msg(2, val)
    log = path / "log"
    cmd = [exe, "observe-stream", log, f"--solo={home}"]
    outputs = []
    rows = []
    for i in range(6):
        start = frame(init)
        if i in (1, 2):
            tx = sign(
                sender,
                a,
                seq=i - 1,
                account=2,
                chain=chain,
                fee_amount=1200,
                messages=[blobs(a, 1)] if i == 2 else None,
            )
            if i == 2:
                tx = msg(1, tx) + msg(2, dict(fields(sample(1)))[2]) + msg(3, b"BLOB")
            start += frame(msg(2, tx))
        time[1] += 1
        tick = frame(msg(8, encode(time)))
        prior = log.read_bytes() if i else frame(init)
        out = list(frames(check_output(cmd, input=start + tick)))
        assert len(out) == 4 + (i in (1, 2))
        if not i:
            outputs.append(out[0])
        outputs.extend(out[-3:])
        wire = log.read_bytes()
        # Model failure after fsync of precommit but before log append.
        log.write_bytes(prior)
        again = list(
            frames(
                check_output(
                    cmd, input=frame(init) + frame(msg(8, num(1, time[1] + 50)))
                )
            )
        )
        assert again[-3:] == out[-3:] and log.read_bytes() == wire
        events = [dict(fields(v)) for k, v in fields(list(frames(wire))[-1]) if k == 8]
        block = b"".join(dict(fields(e[5]))[2] for e in events if 5 in e)
        assert len([v for k, v in fields(dict(fields(block))[2]) if k == 1]) == (
            i in (1, 2)
        )
        pre = dict(fields(events[-1][2]))
        assert (10 in pre) == bool(activate and i + 1 >= activate)
        sig = num(1, 2) + msg(2, addr) + msg(3, pre[5]) + msg(4, pre[8])
        commit = num(1, i + 1) + msg(3, pre[4]) + msg(4, sig)
        rows.append(frame(msg(1, block) + msg(2, vals) + msg(3, commit)))
    pairs = frames(check_output(["target/nodestore_oracle"], input=b"".join(rows)))
    expected = oracle(
        frame(init)
        + b"".join(frame(p) + frame(f) + frame(msg(11)) for p, f in zip(pairs, pairs))
    )
    assert outputs == [r for _, r, _ in expected]
    assert check_output([exe, "observe-chain"], input=wire) == b"".join(
        map(frame, outputs)
    )
    before = (home / "state").read_bytes()
    for bad in [tick, frame(msg(7)), frame(msg(8, num(1, 1)))]:
        result = run(cmd, input=frame(init) + bad, capture_output=True)
        assert (
            result.returncode == 2
            and (home / "state").read_bytes() == before
            and log.read_bytes() == wire
        )
    print(
        activate,
        len(outputs),
        "Rust ABCI replies, six signed blocks and interrupted rounds matched",
    )


if __name__ == "__main__":
    for activate in (0, 2):
        with TemporaryDirectory() as tmp:
            check(Path(tmp), activate)
