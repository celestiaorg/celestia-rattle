"""Test a known authorization in the isolated offline replay harness."""

from commit_vectors import check_output, exe
from Crypto.Hash import keccak
from hyper_queries import CORE, probe
from protocol import fields, frame, frames, msg, num, oracle
from signed_redelegation import history


def run():
    init, finalize, commit = history("empty")[:3]
    delta = oracle(b"".join(map(frame, [init, finalize, commit])))[-1][2]
    packet = b"\x03" + bytes(76) + b"local replay"
    mid = keccak.new(data=packet, digest_bits=256).digest()
    index = (1).to_bytes(8)
    ism = (
        b"0x"
        + (b"router_ism".ljust(20, b"\0") + (42).to_bytes(4) + index).hex().encode()
    )

    def put(k, v):
        return frame(k) + b"\x01" + frame(v)

    # Only the offline replay harness takes external store records.
    writes = put(b"\0" + index, msg(1, ism)) + put(b"\x01" + index + mid, b"")
    it = frames(delta)
    data = b"".join(
        frame(k) + frame(v + writes if k == b"zkism" else v) for k, v in zip(it, it)
    )

    def query(raw):
        return probe(
            CORE, "VerifyDryRun", msg(1, ism) + msg(2, b"0x" + raw.hex().encode()), 1
        )

    reqs = [(init, b""), (finalize, data), (commit, b"")] + [
        (query(p), b"") for p in (packet, packet, packet + b"!", packet)
    ]
    stream = b"".join(frame(q) + frame(d) for q, d in reqs)
    replies = list(frames(check_output([exe, "abci-signed-replay"], input=stream)))
    assert len(replies) == len(reqs)
    for raw, valid in zip(replies[3:], [True, True, False, True], strict=True):
        expected = (msg(7, num(1, 1)) if valid else b"") + num(9, 1)
        assert next(fields(raw))[1] == expected, raw
    print("Read-only verification preserved the seeded zkISM authorization")


if __name__ == "__main__":
    run()
