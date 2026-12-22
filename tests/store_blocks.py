"""Read exported block-store keys, verify parts and compare pruning with Rust."""

from subprocess import check_output, run

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num


def read(archive, ops):
    result = check_output(
        [exe, "store-read"], input=frame(archive) + b"".join(map(frame, ops))
    )
    return [dict(fields(x)).get(1) for x in frames(result)]


def check(archive, raw):
    it = frames(archive)
    entries = dict(zip(it, it))
    ops = [msg(1, k) for k in entries]
    expected = list(entries.values())
    for i, record in enumerate(frames(raw), 1):
        raw_block = dict(fields(record))[1]
        bid = dict(fields(entries[f"H:{i}".encode()]))[1]
        ops.extend([msg(2, num(1, i)), msg(3, dict(fields(bid))[1])])
        expected.extend([raw_block, raw_block])
    assert read(archive, ops) == expected
    assert (
        read(archive, [msg(1, b"missing"), msg(2, num(1, 100000)), msg(3, bytes(32))])
        == [None] * 3
    )
    rollback = check_output(
        ["target/nodestore_oracle", "--store", "rollback"], input=raw
    )
    assert read(archive, [msg(5), msg(6)]) == [None, rollback]
    part = entries[b"P:1:0"]
    corrupted = archive.replace(
        frame(part), frame(part[:-1] + bytes([part[-1] ^ 1])), 1
    )
    bad = run(
        [exe, "store-read"],
        input=frame(corrupted) + frame(msg(2, num(1, 1))),
        capture_output=True,
        check=False,
    )
    assert (
        bad.returncode == 2
        and not bad.stdout
        and b"invalid stored block parts" in bad.stderr
    ), bad.stderr


def prune(archive, stored, state):
    check(archive, stored)

    def encode(d):
        return b"".join(
            (num if isinstance(v, int) else msg)(k, v) for k, v in sorted(d.items())
        )

    for age in [None, 2, 3]:
        d = dict(fields(state))
        if age:
            params = dict(fields(d[10]))
            params[2] = num(1, age) + msg(2, num(1, age)) + num(3, 1024)
            d[10] = encode(params)
        tip = encode(d)
        for height in [1, 3, 6]:
            oracle = check_output(
                ["target/nodestore_oracle", "--store", str(height)],
                input=frame(tip) + stored,
            )
            op = msg(4, num(1, height) + msg(2, tip))
            assert read(archive, [op, msg(6)]) == [None, oracle], (age, height)
    for height in [0, 7]:
        op = msg(4, num(1, height) + msg(2, state))
        bad = run(
            [exe, "store-read"],
            input=frame(archive) + frame(op),
            capture_output=True,
            check=False,
        )
        assert bad.returncode == 2 and not bad.stdout


def recovery(init, blocks, db, states, stream):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    def database(skip):
        data = b"".join(map(frame, list(frames(states))[: -skip * 3]))
        return check_output(["target/nodestore_oracle", "--state", "save"], input=data)

    prior = database(1)
    cmd = [exe, "node-recover"]
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "journal"
        check_output([exe, "abci-signed", path], input=stream)
        expected = path.read_bytes()
        info = check_output([exe, "abci-signed", path], input=frame(msg(3)))
        for state in [db, prior]:
            restored = check_output(
                cmd, input=frame(init) + frame(blocks) + frame(state)
            )
            rebuilt, consensus, journal = frames(restored)
            assert rebuilt == blocks and consensus == db and journal == expected
            other = Path(tmp) / "restored"
            other.write_bytes(journal)
            assert (
                check_output([exe, "abci-signed", other], input=frame(msg(3))) == info
            )

    def reject(blocks, state, reason):
        result = run(
            cmd,
            input=frame(init) + frame(blocks) + frame(state),
            capture_output=True,
            check=False,
        )
        assert (
            result.returncode == 2 and not result.stdout and reason in result.stderr
        ), result.stderr

    reject(blocks, database(2), b"database heights")
    shortened = read(blocks, [msg(5), msg(6)])[1]
    reject(shortened, db, b"database heights")
    it = frames(db)
    entries = dict(zip(it, it))
    result = entries[b"abciResponsesKey:5"]
    reject(
        blocks,
        db.replace(frame(result), frame(result + b"\x08\x01")),
        b"replayed block response mismatch",
    )
    tip = entries[b"stateKey"]
    changed = dict(fields(tip))[13]
    reject(
        blocks,
        db.replace(frame(tip), frame(tip.replace(changed, bytes(32)))),
        b"consensus state mismatch",
    )
    reject(
        blocks,
        db.replace(b"abciResponsesKey:5", b"abciResponsesKey:4"),
        b"duplicate database key",
    )
    it = frames(blocks)
    part = dict(zip(it, it))[b"P:3:0"]
    reject(
        blocks.replace(frame(part), frame(part[:-1] + bytes([part[-1] ^ 1]))),
        db,
        b"invalid stored block parts",
    )
