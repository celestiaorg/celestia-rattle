"""Format-3 interop, corrupt chunk retries and post-restore state transitions."""
from hashlib import sha256
import subprocess
import sys
import zlib
import tempfile
from pathlib import Path
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import TARGET
from signed_replay import recorded, values
from standalone import NETWORKS, tcp_replies


def serve(chain, requests, *args):
    if "--tcp" in sys.argv:
        return list(tcp_replies(((r, None, None) for r in requests),
                                ("abci-signed-snapshots-tcp", chain),
                                args[0] if args else None, restart=False))
    raw = subprocess.check_output([TARGET / "celestia-signed", "abci-signed-snapshots", chain, *args],
                                  input=b"".join(map(frame, requests)))
    replies = list(frames(raw))
    assert len(replies) == len(requests)
    return replies


def snapshot(height, chunks):
    hashes = b"".join(msg(1, sha256(c).digest()) for c in chunks)
    return (num(1, height) + num(2, 3) + num(3, len(chunks))
            + msg(4, sha256(b"".join(chunks)).digest()) + msg(5, hashes))


def plain(reply):
    """The content of a snapshot reply. celestia-rs compresses it unlike Go."""
    kind, body = next(fields(reply))
    if kind == 13:
        return [[dict(fields(meta)).get(i) for i in (1, 2, 3)] for _, meta in fields(body)]
    chunk = dict(fields(body)).get(1)
    return (kind, chunk and zlib.decompress(chunk)) if kind == 15 else reply


def run(name):
    recording = recorded(name)
    data = [(r, a) for r, a, _ in oracle(recording, True) if next(fields(r))[0] in (5, 20, 11)]
    chain = dict(fields(next(fields(data[0][0]))[1]))[2]
    height = len(data) // 4
    prefix = data[:2 * height + 1]
    tail = data[len(prefix):]
    commitment = dict(fields(next(fields(prefix[-2][1]))[1]))[5]
    read = [msg(12), msg(14, num(1, height) + num(2, 3))]
    exported = serve(chain, [r for r, _ in prefix] + read)
    assert exported[:-2] == [a for _, a in prefix], name
    meta, chunk = [dict(fields(next(fields(r))[1]))[1] for r in exported[-2:]]
    assert meta == snapshot(height, [chunk])
    raw = zlib.decompress(chunk)
    names = [dict(fields(m))[1] for item in frames(raw) for tag, m in fields(item) if tag == 1]
    rust = subprocess.check_output([TARGET / "snapshot_oracle", str(height), *names], input=raw)
    assert rust[:32] == commitment and rust[32:] == raw, name

    # Recompress the SDK output and split in the middle of the stream.
    packed = zlib.compress(rust[32:], 1)
    chunks = [packed[:11], packed[11:42], packed[42:]]
    meta = snapshot(height, chunks)
    offer = msg(13, msg(1, meta) + msg(2, commitment))
    parts = [msg(15, num(1, i) + msg(2, c)) for i, c in enumerate(chunks)]
    requests = [offer, parts[1], msg(15, msg(2, b"corrupt")), *parts, msg(3)]
    answers = serve(chain, requests + [r for r, _ in tail])
    codes = [dict(fields(next(fields(r))[1]))[1] for r in answers[:6]]
    assert codes == [1, 3, 3, 1, 1, 1], (name, codes)
    info = dict(fields(next(fields(answers[6]))[1]))
    assert info[4] == height and info[5] == commitment
    for i, ((_, expected), actual) in enumerate(zip(tail, answers[7:], strict=True)):
        assert actual == expected, (name, height, i, expected[:20], actual[:20])
    # A restart discards incomplete restores. Once accepted, the restore
    # and each later commit must survive separate process restarts.
    with tempfile.TemporaryDirectory() as tmp:
        journal = Path(tmp) / "state"
        serve(chain, [offer, parts[0]], journal)
        lost = serve(chain, [parts[1]], journal)
        assert dict(fields(next(fields(lost[0]))[1]))[1] == 2
        assert serve(chain, requests, journal) == answers[:7]
        assert serve(chain, [msg(3)], journal) == answers[6:7]
        assert serve(chain, [r for r, _ in tail], journal) == answers[7:]
        final = serve(chain, [msg(3)], journal)
        last = next(a for r, a in reversed(data) if next(fields(a))[0] == 21)
        assert dict(fields(next(fields(final[0]))[1]))[5] == dict(fields(next(fields(last))[1]))[5]
    if name == "empty":
        # A valid transport checksum never substitutes for the trusted root.
        for root, payload in [(bytes(32), packed), (commitment, packed[:-2]),
                              (commitment, zlib.compress(raw + frame(msg(3, b""))))]:
            bad = msg(13, msg(1, snapshot(height, [payload])) + msg(2, root))
            rejected = serve(chain, [bad, msg(15, msg(2, payload)), msg(3)])
            assert dict(fields(next(fields(rejected[1]))[1]))[1] == 5
            assert not dict(fields(next(fields(rejected[2]))[1])).get(4)
    print(name, height, len(tail), "post-restore replies matched")


if __name__ == "__main__":
    for name in [n for n in sys.argv[1:] if n != "--tcp"] or NETWORKS:
        run(name)
