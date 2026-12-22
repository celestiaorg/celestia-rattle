"""Rebuild validator history in Rust and compare every state RPC at every height."""

from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from block_rpc import same
from protocol import fields, frames, frame
from rpc import exe, fixture, http_cases

methods = ("block_results", "consensus_params", "signed_block", "validators")


def test(name, path):
    init, raw = fixture(name)
    blocks, state, journal = frames(
        check_output([exe, "import-blocks"], input=init + raw)
    )
    archive = path.with_suffix(".blocks")
    db = path.with_suffix(".state")
    archive.write_bytes(blocks)
    db.write_bytes(state)
    path.write_bytes(journal)
    it = frames(raw)
    pairs = list(zip(it, it))
    items = frames(state)
    entries = dict(zip(items, items))
    responses = [
        entries[f"abciResponsesKey:{i + 1}".encode()] for i in range(len(pairs))
    ]
    initial = next(frames(check_output([exe, "abci-signed"], input=init)))
    history = frame(next(fields(next(frames(init))))[1]) + frame(
        next(fields(initial))[1]
    )
    for (block, commit), result in zip(pairs, responses, strict=True):
        history += (
            frame(dict(fields(commit))[3])
            + frame(dict(fields(block))[1])
            + frame(result)
        )
    states = list(
        frames(check_output(["target/nodestore_oracle", "--state"], input=history))
    )
    data = bytearray()
    calls = []
    for i, ((block, commit), result, prior) in enumerate(
        zip(pairs, responses, states[:-1], strict=True)
    ):
        m = dict(fields(prior))
        data += b"".join(map(frame, [block, commit, m[7], m[10], result]))
        calls.extend(f"/{method}?height={i + 1}".encode() for method in methods)
    expected = list(frames(check_output(["target/rpc_oracle", "--state"], input=data)))
    assert len(expected) == len(calls)
    recorded = list(http_cases(name, set(methods) | {"tx"}))
    for req, resp, *_ in recorded:
        calls.append(req)
        expected.append(resp)
    args = [exe, "rpc", path, archive, db]
    actual = frames(check_output(args, input=b"".join(map(frame, calls))))
    for a, b in zip(expected, actual, strict=True):
        same(a, b)
    tip = entries[b"stateKey"]
    root = dict(fields(tip))[13]
    entries[b"stateKey"] = tip.replace(root, bytes(32))
    db.write_bytes(b"".join(frame(k) + frame(v) for k, v in entries.items()))
    reject = run(args, input=b"", capture_output=True, check=False)
    assert reject.returncode == 2 and b"consensus state disagrees" in reject.stderr
    print(
        name,
        len(calls) - len(recorded),
        "Rust state replies,",
        len(recorded),
        "Go calls and mismatched store check passed",
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for name in ("staking", "ibc", "blob"):
            test(name, Path(tmp) / name)
