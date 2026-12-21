"""Compare both versions' authz and feegrant queries on standalone history."""
from protocol import fields, frame, msg, num, oracle
from signed_replay import ROOT, values
from signed_check import execute


def run(net):
    requests, probes, stream = [], [], []
    pairs = {}
    created = {}
    for req, _, _ in oracle((ROOT / net / "abci.rec").read_bytes(), True):
        kind, body = next(fields(req))
        if kind not in (5, 11, 20):
            continue
        requests.append(req)
        stream.append(req)
        if kind == 20:
            h = dict(fields(body))[5]
            for tx in values(body, 1):
                for item in values(dict(fields(tx))[1], 1):
                    any_msg = dict(fields(item))
                    if any_msg[1].endswith((b".MsgGrant", b".MsgGrantAllowance")):
                        m = dict(fields(any_msg[2]))
                        created.setdefault(any_msg[1].split(b".")[1], h)
                        pairs.setdefault(any_msg[1].split(b".")[1], (m[1], m[2]))
        if kind != 11:
            continue
        for module, (source, dest) in pairs.items():
            root = b"/cosmos." + module + b".v1beta1.Query/"
            page = num(3, 1) + num(4, 1) + num(5, 1)
            pair = msg(1, source) + msg(2, dest)
            routes = []
            if module == b"authz":
                routes = [(b"Grants", pair), (b"GranterGrants", msg(1, source) + msg(2, page)),
                          (b"GranteeGrants", msg(1, dest))]
            else:
                routes = [(b"Allowances", msg(1, dest)),
                          (b"AllowancesByGranter", msg(1, source) + msg(2, page))]
            if h == created[module]:
                if module == b"authz":
                    routes.append((b"Grants", pair + msg(3, b"/cosmos.bank.v1beta1.MsgSend")))
                else:
                    routes.append((b"Allowance", pair))
            for route, data in routes:
                probe = msg(6, msg(1, data) + msg(2, root + route) + num(3, h))
                probes.append(probe)
                stream.append(probe)
    expected = [next(fields(a)) for r, a, _ in oracle(b"".join(map(frame, stream)))
                if next(fields(r))[0] == 6]
    results = execute(requests + probes)[len(requests):]
    assert len(pairs) == 2 and len(probes) > 100
    for q, got, want in zip(probes, results, expected, strict=True):
        assert got == want and got[0] == 7 and not dict(fields(got[1])).get(1), (q, got, want)
    print(net, len(probes), "historical grant queries")


if __name__ == "__main__":
    for name in ("authz-feegrant", "v9-authz-feegrant"):
        run(name)
