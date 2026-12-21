"""Exercise certificate validation before the outer transaction check."""
from protocol import fields, msg, oracle
from signed_check import execute
from signed_replay import ROOT, values


def tamper(tx, part):
    assert len(part) and tx.count(part) == 1
    return tx.replace(part, bytes([part[0] ^ 1]) + part[1:])


if __name__ == "__main__":
    requests = []
    for req, answer, _ in oracle((ROOT / "fibre" / "abci.rec").read_bytes(), True):
        kind, body = next(fields(req))
        if kind == 20 and dict(fields(body))[5] == 27:
            tx, = values(body, 1)
            break
        if kind in (5, 20, 11):
            requests.append(req)
    body = dict(fields(tx))[1]
    any_msg = dict(fields(body))[1]
    m = dict(fields(dict(fields(any_msg))[2]))
    promise = dict(fields(m[2]))
    invalid = [(m[3], b"invalid validator signature"),
               (promise[9], b"invalid promise signature"),
               (promise[6], b"invalid promise signature"),
               (promise[1], b"invalid Fibre promise")]
    checks = [tamper(tx, part) for part, _ in invalid] + [tx]
    results = execute(requests + [msg(8, msg(1, t)) for t in checks])
    errors = [dict(fields(v)).get(3) for k, v in results if k == 9]
    assert errors == [reason for _, reason in invalid]+[None], errors
    print("Fibre CheckTx rejected four modified certificates and accepted the original")
