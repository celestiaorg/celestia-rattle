"""Restart a signer with a Comet consensus WAL and check durable ordering."""

from hashlib import sha256
from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from apply_chain import address, ec, encode, exe, genesis, history
from protocol import fields, frame, msg, num


def records(data):
    while data:
        size = int.from_bytes(data[4:8], "big")
        assert 0 < size <= len(data) - 8
        yield data[: 8 + size]
        data = data[8 + size :]


def scenario(path):
    chain = dict(fields(next(fields(history("empty")[0]))[1]))[2]
    home = path / "validator"
    pub = check_output([exe, "validator-init", home, chain])
    init, _, time = genesis(
        pub, address(ec.generate_private_key(ec.SECP256K1())), sha256(pub).digest()[:20]
    )
    wal = home / "consensus.wal"
    log = path / "log"
    cmd = [exe, "observe-stream", log, f"--solo={home}", "--consensus-wal=on"]
    state = home / "state"
    original = state.read_bytes()
    for height in range(1, 4):
        time[1] += 1
        tick = frame(msg(8, encode(time)))
        check_output(cmd, input=frame(init) + tick)
        raw = wal.read_bytes()
        entries = list(records(raw))
        assert len(entries) == 1 + 4 * height
        assert (
            check_output(["target/nodestore_oracle", "--wal-roundtrip"], input=raw)
            == raw
        )
        assert check_output(["./celestia", "wal-prefix"], input=raw) == raw
        for i, entry in enumerate(entries):
            envelope = dict(fields(dict(fields(entry[8:]))[2]))
            if i % 4 == 0:
                assert dict(fields(envelope[4])).get(1, 0) == i // 4
            else:
                packet = dict(fields(envelope[2]))[1]
                kind, signed = next(fields(packet))
                payload = dict(fields(dict(fields(signed))[1]))
                assert (kind, payload[1], payload[2]) == (
                    (3 if i % 4 == 1 else 6),
                    (32, 1, 2)[i % 4 - 1],
                    i // 4 + 1,
                )
        # A durable observer decision can precede its EndHeight marker.
        wal.write_bytes(b"".join(entries[:-1]))
        check_output(cmd, input=frame(init))
        repaired = list(records(wal.read_bytes()))
        assert repaired[:-1] == entries[:-1] and len(repaired) == len(entries)

    def refuse(reason):
        before = log.read_bytes(), wal.read_bytes(), state.read_bytes()
        p = run(cmd, input=frame(init) + tick, capture_output=True)
        assert p.returncode and reason in p.stderr, (p.returncode, p.stderr)
        assert before == (log.read_bytes(), wal.read_bytes(), state.read_bytes())

    valid = wal.read_bytes()
    # Every individual checksum and signature remains valid when a complete
    # marker disappears. Only the height transition exposes the gap.
    for missing in (0, 4, 8):
        wal.write_bytes(b"".join(repaired[:missing] + repaired[missing + 1 :]))
        refuse(b"invalid local WAL position")
    wal.write_bytes(valid[:-1])
    refuse(b"truncated consensus WAL")
    wal.write_bytes(valid[:-1] + bytes([valid[-1] ^ 1]))
    refuse(b"damaged consensus WAL")
    # A valid CRC cannot substitute for the local proposal signature.
    proposal = entries[1][8:]
    invalid = proposal[:-1] + bytes([proposal[-1] ^ 1])
    encoded = check_output(["./celestia", "wal-encode"], input=frame(invalid))
    wal.write_bytes(valid.replace(entries[1], encoded))
    refuse(b"invalid WAL signature")
    wal.write_bytes(valid)
    state.write_bytes(original)
    refuse(b"validator state behind")
    print(
        "Rust round-tripped 13 WAL records, recovered three end markers and rejected corruption and signer rollback"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        scenario(Path(tmp))
