"""Compare malformed transactions through both CheckTx and FinalizeBlock."""
import subprocess
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import TARGET
from signed_replay import ROOT
from test_bank import A, B, send


def cases():
    body = msg(1, send(A, B, 5))
    yield from [b"", b"\0", b"\x0a", msg(1), msg(4), msg(2)+msg(1),
                msg(1, b"\xff"), msg(1, msg(7)), msg(1, msg(1, msg(1, b"/bad"))),
                msg(2, msg(9)), msg(1)+msg(1), msg(1, body)]
    coin = lambda amount: msg(1, msg(1, b"utia")+msg(2, amount))
    def tx(gas=200000, fee=coin(b"800"), extra=b"", n=1):
        return msg(1, body+extra)+msg(2, msg(2, fee+num(2, gas)))+msg(3, b"s"*64)*n
    yield from [tx(n=0), tx(n=2), tx(fee=coin(b"-1")), tx(fee=coin(b"")),
                tx(gas=2**63), tx(extra=msg(2,b"x"*257)), tx(extra=num(3,1)),
                tx(gas=0), tx(gas=999), tx(gas=1000), tx(gas=1500)]


def requests(net):
    for req, _, _ in oracle((ROOT / net / "abci.rec").read_bytes(), True):
        kind, value = next(fields(req))
        if kind == 20 and dict(fields(value))[5] == 2:
            break
        if kind in (5, 20, 11):
            yield req
    for tx in cases():
        yield msg(8, msg(1, tx))
    yield msg(20, value+b"".join(msg(1,t) for t in cases()))
    yield msg(11)


def check(net):
    stream = b"".join(map(frame, requests(net)))
    actual = frames(subprocess.check_output([TARGET/"celestia-signed", "abci-signed"], input=stream))
    for i, (got, (_, ref, _)) in enumerate(zip(actual, oracle(stream), strict=True)):
        assert got == ref, (net,i,got[:180],ref[:180])
    print(net, len(list(cases())), "ante errors matched in CheckTx and FinalizeBlock")


if __name__ == "__main__":
    for network in ("empty", "v9-empty"):
        check(network)
