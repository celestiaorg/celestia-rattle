"""Replay transient admissions, transaction lookups and check results in order."""

import re
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from rpc import exe, fixture, frame, frames, http_cases

methods = {
    "tx_status",
    "tx_status_batch",
    "num_unconfirmed_txs",
    "unconfirmed_txs",
    "check_tx",
    "broadcast_tx_sync",
    "broadcast_tx_async",
}


def test(name, path):
    store = path.with_suffix(".blocks")
    if not store.exists():
        blocks, _, journal = frames(
            check_output([exe, "import-blocks"], input=b"".join(fixture(name)))
        )
        store.write_bytes(blocks)
        path.write_bytes(journal)
    cases = list(http_cases(name, methods))
    raw = b"".join(frame(req) for req, *_ in cases)
    actual = frames(check_output([exe, "rpc-pool", path, store], input=raw))
    errors = []
    normalized = 0

    def normalize(raw):
        # Same two formatting differences as celestia-rs rpc/tests/corpus.rs.
        return re.sub(
            rb" \[celestiaorg/[^\]]+\]",
            b"",
            raw.replace(b"proto:\xc2\xa0", b"").replace(b"proto: ", b""),
        )

    for (req, expected, *_), got in zip(cases, actual, strict=True):
        if (
            got != expected
            and b"tx parse error [" in expected
            and normalize(got) == normalize(expected)
        ):
            normalized += 1
            continue
        if got != expected:
            i = next(
                (i for i, (x, y) in enumerate(zip(got, expected)) if x != y),
                min(len(expected), len(got)),
            )
            errors.append((req[:36], got[i : i + 85], expected[i : i + 85]))
    print(
        name,
        len(cases),
        normalized,
        "normalized decoder logs",
        len(errors),
        "differences",
    )
    for err in errors[:12]:
        print(err)
    return len(errors)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        assert sum(test(n, Path(tmp) / n) for n in ("staking", "blob", "ibc")) == 0
