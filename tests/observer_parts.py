"""Transport real and synthetic blocks through the observer with signed proposals."""

from subprocess import check_output
from commit_vectors import exe, corpus
from blocks import build
from height_votes import fixture
from protocol import fields, frame, frames, num, msg


def run():
    cases = [
        (build(c), bytes.fromhex(c["hash"]))
        for c in corpus("ctypes/blocks")["cases"]
        if not c["from_proto_err"] and 65536 < c["size"] < 300000
    ][:10]
    for name in ["empty", "blob"]:
        blocks = corpus("ctypes/real-blocks-" + name)["blocks"]
        cases.extend(
            (bytes.fromhex(c["block"]), bytes.fromhex(c["block_id_hash"]))
            for c in blocks[:8]
        )
    cases.append((b"incomplete" * 16000, b"X" * 32))
    requests = b"".join(frame(num(1, 65536) + msg(2, raw)) for raw, _ in cases)
    parts = check_output([exe, "consensus", "parts"], input=requests)
    histories = []
    for i, ((_, digest), reply) in enumerate(zip(cases, frames(parts), strict=True)):
        head, vote, a, b, nil, proposal = fixture(0)
        chunks = [v for k, v in fields(reply) if k == 2]
        root = dict(fields(reply))[1]
        bid = msg(1, digest) + msg(2, num(1, len(chunks)) + msg(2, root))

        def part(raw, h=3):
            return msg(3, b"p") + msg(5, raw) + num(6, h) + num(7, 7)

        events = [
            num(1, 10**9),
            part(chunks[0]),
            msg(4, proposal(0, 0, bid)),
            part(chunks[0], 4),
        ]
        first = dict(fields(chunks[0]))
        corrupt = msg(2, bytes([first[2][0] ^ 1]) + first[2][1:]) + msg(3, first[3])
        events.append(part(corrupt))
        for raw in reversed(chunks):
            events.extend([part(raw), part(raw)])
        for j in range(3):
            events.append(msg(2, dict(fields(vote(0, j, nil, 1)))[5]))
        histories.append(
            head + num(3, 1712000000) + b"".join(msg(8, e) for e in events)
        )
    data = b"".join(map(frame, histories))
    expected = check_output(["target/nodestore_oracle", "--observer"], input=data)
    actual = check_output([exe, "consensus", "observer"], input=data)
    n = 0
    for i, (x, y) in enumerate(zip(frames(expected), frames(actual), strict=True)):
        for j, ((_, a), (_, b)) in enumerate(zip(fields(x), fields(y), strict=True)):
            assert a == b, (i, j, dict(fields(a)), dict(fields(b)))
            n += 1
        if i < len(cases) - 1:
            assert dict(fields(a))[12] == cases[i][1]
            assert dict(fields(a))[2] == 6
        else:
            assert 12 not in dict(fields(a))
    print(len(cases), "block deliveries and", n, "observer steps matched")


if __name__ == "__main__":
    run()
