"""Data commitment and inclusion routes against CometBFT and live Rust proofs."""

from subprocess import check_output
from tempfile import TemporaryDirectory
from pathlib import Path
from rpc import exe, fixture, frames, frame, http_cases, json
from protocol import fields, oracle
from inclusion import query
from signed_redelegation import history


def test(name, path):
    init, data = fixture(name)
    blocks, _, journal = frames(check_output([exe, "import-blocks"], input=init + data))
    store = path.with_suffix(".blocks")
    store.write_bytes(blocks)
    path.write_bytes(journal)
    go = list(
        http_cases(
            name,
            {
                "data_commitment",
                "data_root_inclusion_proof",
                "prove_shares",
                "prove_shares_v2",
            },
        )
    )
    records = frames(data)
    roots = []
    probes = history("empty")[:3]
    share_calls = []
    for block, _ in zip(records, records):
        h = dict(fields(dict(fields(block))[1]))
        for start, end in [(0, 1), (0, 2), (1, 2)]:
            probes.append(query(f"shareInclusionProof/{start}/{end}", block))
            for method in ["prove_shares", "prove_shares_v2"]:
                share_calls.append(
                    json.dumps(
                        dict(
                            id=len(share_calls),
                            method=method,
                            params=list(map(str, [h[3], start, end])),
                        )
                    ).encode()
                )
        roots.append(h[3].to_bytes(8, "big") + h[7])
    requests = []
    vectors = []

    def add(method, *args):
        requests.append(
            json.dumps(
                dict(id=len(requests), method=method, params=list(map(str, args)))
            ).encode()
        )

    for n in [1, 2, 3, 4, 5, 7, 8, 9, 16, 17, len(roots)]:
        for a in sorted({1, len(roots) - n + 1}):
            vectors.append(frame(b"".join(roots[a - 1 : a + n - 1])))
            add("data_commitment", a, a + n)
            for h in range(a, a + n):
                add("data_root_inclusion_proof", h, a, a + n)
    expected = list(
        frames(check_output(["target/rpc_oracle", "--roots"], input=b"".join(vectors)))
    )
    assert len(expected) == len(requests)
    replies = oracle(b"".join(map(frame, probes)))[3:]
    encoded = b"".join(frame(resp) * 2 for _, resp, _ in replies)
    expected.extend(
        frames(check_output(["target/rpc_oracle", "--shares"], input=encoded))
    )
    requests.extend(share_calls)
    for req, resp, _, _ in go:
        requests.append(req)
        expected.append(resp)
    raw = b"".join(map(frame, requests))
    actual = frames(check_output([exe, "rpc", path, store], input=raw))
    errors = []
    for req, a, e in zip(requests, actual, expected, strict=True):
        if a != e:
            errors.append((req[:75], a[:178], e[:178]))
    assert not errors, (len(errors), errors[-2:])
    print(
        name, len(expected) - len(go), "Rust vectors and", len(go), "Go results matched"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for name in ("blob", "staking", "ibc"):
            test(name, Path(tmp) / name)
