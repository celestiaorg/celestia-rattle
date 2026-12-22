"""Execute signed Go rpc fixtures and compare complete replies and node databases."""

import gzip
from subprocess import check_output, run

from commit_vectors import exe, root
from protocol import fields, frame, frames, msg, oracle


def fixture(name):
    folder = root.parent / "rpccorpus" / name
    genesis = (folder / "genesis.json").read_bytes()
    init = check_output([exe, "genesis-request"], input=genesis)
    assert init == check_output(["target/nodestore_oracle", "--genesis"], input=genesis)
    return init, gzip.decompress((folder / "blocks.bin.gz").read_bytes())


def test(name):
    init, data = fixture(name)
    raw = init + data
    f = frames(data)
    pairs = list(zip(f, f))
    replies = check_output([exe, "apply-blocks"], input=raw)
    responses = list(frames(replies))
    assert len(responses) == 1 + len(pairs) * 3
    states = frame(next(fields(next(frames(init))))[1]) + frame(
        next(fields(responses[0]))[1]
    )
    results = []
    for (block, commit), response in zip(pairs, responses[2::3], strict=True):
        result = next(fields(response))[1]
        results.append(result)
        states += (
            frame(dict(fields(commit))[3])
            + frame(dict(fields(block))[1])
            + frame(result)
        )

    def reference(*args, content):
        return check_output(["target/nodestore_oracle", *args], input=content)

    history = list(frames(reference("--state", content=states)))
    records = []
    for (block, commit), state in zip(pairs, history[:-1], strict=True):
        records.append(msg(1, block) + msg(2, dict(fields(state))[7]) + msg(3, commit))
    requests = frames(reference(content=b"".join(map(frame, records))))
    stream = init + b"".join(
        frame(p) + frame(f) + frame(msg(11)) for p, f in zip(requests, requests)
    )
    rows = oracle(stream)
    for i, (observed, (_, expected, _)) in enumerate(zip(responses, rows, strict=True)):
        assert expected == observed, (name, i, len(expected), len(observed))
    blocks, state, journal = frames(check_output([exe, "import-blocks"], input=raw))
    stored = b"".join(
        frame(r + msg(8, f)) for r, f in zip(records, results, strict=True)
    )
    assert blocks == reference("--store", content=stored), name
    assert state == reference("--state", "save", content=states), name
    assert journal
    decisions = init + b"".join(frame(msg(7, msg(1, b) + msg(2, c))) for b, c in pairs)
    assert check_output([exe, "observe-chain"], input=decisions) == replies
    assert list(frames(check_output([exe, "observe-store"], input=decisions))) == [
        blocks,
        state,
        journal,
    ]
    first = init + frame(pairs[0][0]) + frame(pairs[0][1])
    for bad in (
        init + frame(pairs[0][0]),
        first[:-1] + bytes([first[-1] ^ 1]),
        first + frame(pairs[-1][0]) + frame(pairs[-1][1]),
    ):
        result = run([exe, "apply-blocks"], input=bad, capture_output=True, check=False)
        assert result.returncode == 2 and not result.stdout
    print(
        name,
        len(records),
        "signed Go blocks,",
        len(rows),
        "Rust replies and both stores matched",
    )


if __name__ == "__main__":
    for name in ("staking", "ibc", "blob"):
        test(name)
