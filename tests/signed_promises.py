"""Compare outer signature failures and independently exercise Fibre certificates."""
import json
from cryptography.hazmat.primitives.asymmetric import ec
from signed_check import address, sign
from protocol import frame, num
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
    stream = b"".join(map(frame, requests + [msg(8, msg(1, t)) for t in checks]))
    want = [next(fields(a)) for r,a,_ in oracle(stream) if next(fields(r))[0] == 8]
    actual = [(k,v) for k,v in results if k == 9]
    assert actual == want and len(actual) == 5
    assert all(dict(fields(v)).get(1) == 4 for _,v in actual[:-1])
    assert not dict(fields(actual[-1][1])).get(1)

    # Sign each changed body with a fresh test relayer so the outer account
    # check passes and the certificate validation code runs.
    key = ec.generate_private_key(ec.SECP256K1())
    sender = address(key)
    init = dict(fields(dict(fields(requests[0]))[5]))
    app = json.loads(init[5])
    accounts = app["auth"]["accounts"]
    accounts.append(dict(accounts[0], address=sender.decode(), account_number="2", pub_key=None))
    app["bank"]["balances"].append({"address":sender.decode(),"coins":[{"amount":"1000000","denom":"utia"}]})
    app["bank"]["supply"][0]["amount"]=str(int(app["bank"]["supply"][0]["amount"])+1000000)
    requests[0] = msg(5,msg(1,init[1])+msg(2,init[2])+msg(3,init[3])+msg(5,json.dumps(app).encode())+num(6,init[6]))
    checks=[]
    for part,_ in invalid:
        payload=tamper(any_msg,part).replace(m[1],sender)
        signed=sign(key,sender,seq=0,chain=init[2],account=2,messages=[payload],gas=400000,fee_amount=20000)
        checks.append(msg(8,msg(1,signed)))
    errors=[dict(fields(v)).get(3) for k,v in execute(requests+checks) if k==9]
    assert len(errors)==4 and errors[0].startswith(b"validator signature validation failed: invalid signature at index 0:"), errors
    assert errors[1:]==[reason for _,reason in invalid[1:]], errors
    print("Matched all five SDK replies and rejected four independently signed certificate changes")
