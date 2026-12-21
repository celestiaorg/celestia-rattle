"""Check standalone evidence queries before and after a repeated report."""
from hashlib import sha256
from protocol import fields, frame, msg, num, oracle
from signed_replay import ROOT, values
from signed_check import execute

PREFIX = b"/cosmos.evidence.v1beta1.Query/"


def query(height, method=b"AllEvidence", data=b""):
    return msg(6, msg(1, data) + msg(2, PREFIX + method) + num(3, height))


def main():
    chain = []
    for req, _, _ in oracle((ROOT / "evidence/abci.rec").read_bytes(), True):
        if next(fields(req))[0] in (5, 20, 11):
            chain.append(req)
    probes = [query(h) for h in (19, 20, 30, 40)]
    rows = execute(chain + probes)[-len(probes):]
    decoded = [values(dict(fields(raw))[7], 1) for kind, raw in rows if kind == 7]
    assert len(decoded) == 4 and decoded[0] == [] and len(decoded[1]) == 1
    assert decoded[1] == decoded[2] == decoded[3]
    evidence = dict(fields(decoded[1][0]))
    assert evidence[1] == b"/cosmos.evidence.v1beta1.Equivocation"
    digest = sha256(evidence[2]).hexdigest().encode()
    for h in (20, 30, 40):
        probes += [query(h, b"Evidence", msg(2, key)) for key in (digest, digest.upper())]
        probes.append(query(h, data=msg(1, num(3, 1) + num(4, 1) + num(5, 1))))
    # The Rust fixture backend prunes old versions. Ask it immediately
    # after each commit and ask Rattle for those roots at the end.
    ordered = sorted(probes, key=lambda q: dict(fields(next(fields(q))[1]))[3])
    requests = []
    height = 0
    for req in chain:
        requests.append(req)
        if next(fields(req))[0] == 11:
            height += 1
            requests.extend(q for q in ordered if dict(fields(next(fields(q))[1]))[3] == height)
    stream = b"".join(map(frame, requests))
    want = [next(fields(a)) for r, a, _ in oracle(stream) if next(fields(r))[0] == 6]
    got = execute(chain + ordered)[-len(probes):]
    assert len(want) == len(probes)
    for a, b in zip(got, want, strict=True):
        assert a == b and a[0] == 7, (a, b)
    print(f"Matched {len(want)} standalone historical evidence queries")


if __name__ == "__main__":
    main()
