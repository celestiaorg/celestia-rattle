"""Compare RPC responses with recorded Go calls and live Rust CometBFT encoders."""

from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from commit_vectors import corpus
from rpc import exe, fixture, frame, frames, http_cases

methods = {"block", "blockchain", "header", "commit", "block_by_hash", "header_by_hash"}


def same(a, b):
    if a != b:
        i = next(
            (i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b))
        )
        raise AssertionError((i, a[i : i + 98], b[i : i + 98]))


def evidence():
    raw = b"".join(
        frame(bytes.fromhex(item)) for item in corpus("ctypes/evidence")["valid"]
    )
    rust = check_output(["target/rpc_oracle", "--evidence"], input=raw)
    observed = check_output([exe, "consensus", "evidence-json"], input=raw)
    for a, b in zip(frames(rust), frames(observed), strict=True):
        same(a, b)
    print(len(list(frames(rust))), "evidence encodings matched")


def test(n, path):
    init, data = fixture(n)
    blocks, _, journal = frames(check_output([exe, "import-blocks"], input=init + data))
    store = path.with_suffix(".blocks")
    store.write_bytes(blocks)
    path.write_bytes(journal)
    cases = list(http_cases(n, methods))
    raw = frames(data)
    records = b"".join(frame(block) for block, _ in zip(raw, raw))
    expected = list(
        frames(check_output(["target/rpc_oracle", "--blocks"], input=records))
    )
    requests = [a for a, *_ in cases] + [
        f"/block?height={i + 1}".encode() for i in range(len(expected))
    ]
    out = frames(
        check_output([exe, "rpc", path, store], input=b"".join(map(frame, requests)))
    )
    for _, b, *_ in cases:
        same(next(out), b)
    for a, b in zip(expected, out, strict=True):
        actual = b.split(b',"block":', 1)[1][:-2]
        same(a, actual)
    print(n, len(cases), "Go replies and", len(expected), "Rust blocks matched")


if __name__ == "__main__":
    evidence()
    with TemporaryDirectory() as tmp:
        for n in ("staking", "ibc", "blob"):
            test(n, Path(tmp) / n)
