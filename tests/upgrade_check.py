"""Mempool check context immediately before and after the app version switch."""

from cryptography.hazmat.primitives.asymmetric import ec
import json
from protocol import fields, frame, msg, num, oracle
from signed_redelegation import history
from signed_check import address, sign, send, execute


def funded(net, configure=None):
    init, *requests = history(net)
    header = dict(fields(next(fields(init))[1]))
    genesis = json.loads(header[5])
    key = ec.generate_private_key(ec.SECP256K1())
    a = address(key)
    b = genesis["auth"]["accounts"][0]["address"].encode()
    genesis["auth"]["accounts"].append(
        dict(
            genesis["auth"]["accounts"][0],
            address=a.decode(),
            pub_key=None,
            account_number="2",
            sequence="0",
        )
    )
    genesis["bank"]["balances"].append(
        dict(address=a.decode(), coins=[dict(denom="utia", amount="1500000")])
    )
    supply = genesis["bank"]["supply"][0]
    supply["amount"] = str(int(supply["amount"]) + 1500000)
    if configure:
        configure(genesis, a, b)
    init = msg(
        5,
        next(fields(init))[1].replace(
            msg(5, header[5]), msg(5, json.dumps(genesis).encode()), 1
        ),
    )

    return init, requests, key, a, b, header[2]


def run(net):
    init, requests, key, a, b, chain = funded(net)

    def tx(timeout, seq=0, gas=200000, account=2):
        raw = sign(
            key,
            a,
            seq=seq,
            account=account,
            chain=chain,
            timeout=timeout,
            messages=[send(a, b, 1)],
            fee_amount=10000,
            gas=gas,
        )
        return msg(8, msg(1, raw))

    items = [init]
    for i, req in enumerate(requests):
        items.append(req)
        # Finalize and Commit alternate. Commit 15 switches the runtime.
        if 27 <= i <= 33:
            items.extend([tx(5), tx(0, 1), tx(0, 2, gas=200), tx(5, account=0)])
        if i >= 33:
            break
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, items)))]
    actual = execute(items)
    for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
        if x != y:
            print(i, str(x)[:150], str(y)[:150])
    assert actual == expected
    print(net, len(items), "replies matched")


if __name__ == "__main__":
    run("v9-upgrade")
