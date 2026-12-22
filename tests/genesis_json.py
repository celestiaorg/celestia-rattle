"""Match InitChain's JSON decoding and last-value semantics in the SDK."""

import json

from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def errors(wrap):
    cases = [
        b"{}",
        b"null",
        b'{"auth":null}',
        b'{"auth":{}}',
        b"a",
        b"{a:1}",
        b'{"a":1,}',
        b'{"a":1 "b":0}',
        b'{"a"0}',
        b"[]x",
        b'["\\q"]',
        b"[1,]",
        b"[1 2]",
        b"1e999",
        b"0.",
        b"01",
        b'["\xff"]',
        b'["\\ud800"]',
        b'["\\udc00"]',
        b'["\\u0"]',
        b'["\\u000z"]',
        b'["\n"]',
        b"[" * 128 + b"]" * 128,
        b"trux",
        b"0e-",
        b'["\\ud800\\u0001"]',
        b"\n\n  ",
        b"[1e+]",
        b"\x00",
    ]
    for sample in (
        b'{"auth":{"a":[-1.0e2,null,true,false,"str\\u00ff\\n"]}}',
        b'{"a":"\\ud800\\udc01"}',
        b'{\n   "a" : [ 1,  2 , 3 ]\n}',
    ):
        cases.extend(sample[:i] for i in range(len(sample)))
    requests = list(map(wrap, cases))
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))]
    for v, x, y in zip(cases, expected, execute(requests), strict=True):
        assert x == y and x[0] == 1, (v, x, y)
    return len(cases)


def run(net):
    init, first, commit, second = history(net)[:4]
    body = next(fields(init))[1]
    raw = dict(fields(body))[5]

    def wrap(data):
        return msg(5, body.replace(msg(5, raw), msg(5, data), 1))

    count = errors(wrap)
    app = json.dumps(json.loads(raw), separators=(",", ":")).encode()
    cases = [
        b'{"mint":null,"auth":null,' + app[1:],
        app.replace(b'"auth":', b'"\\u0061uth":', 1),
        app.replace(b'"utia"', b'"ut\\u0069a"'),
        app.replace(
            b'"mint":{"bond_denom":"utia"}',
            b'"mint":{"bond_denom":"atom","bond\\u005fdenom":"utia"}',
        ),
        app[:-1] + b',"mi\\u006et":{"bond_denom":"atom"}}',
        app[:-1] + b',"extra":' + b"[" * 126 + b"]" * 126 + b"}",
    ]
    for i, data in enumerate(cases):
        assert data != app
        requests = [wrap(data), first, commit, second, commit, msg(3)]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)
        assert expected[0][0] == 6 and expected[3][0] == 21
        for j, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, i, j, x[1][:100], y[1][:100])
    print(
        net,
        count,
        "invalid JSON or missing module responses and",
        len(cases),
        "genesis sequences matched",
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
