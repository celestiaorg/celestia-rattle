"""Sign two valid outer transactions for one Fibre promise. Only one can settle."""

import json
from hashlib import new, sha256

from cryptography.hazmat.primitives.asymmetric import ec
from proposal_limits import process
from protocol import fields, frame, msg, num, oracle
from signed_check import address, bech32, execute, sign
from signed_redelegation import history, values


def fixture(configure=None, chain=None):
    req = history("fibre")[:54]
    block = next(fields(req.pop()))[1]
    h = dict(fields(block))
    assert h[5] == 27
    (tx,) = values(block, 1)
    item = dict(fields(dict(fields(tx))[1]))[1]
    owner = dict(fields(dict(fields(item))[2]))[1]
    init = dict(fields(next(fields(req[0]))[1]))
    app = json.loads(init[5])
    if chain is not None:
        import base64
        from genesis_signatures import fixture as genesis
        from signed_registration import register

        # Re-sign the validator registration for the new chain domain.
        init[2] = chain
        _, _, app, sk, sender, _, _ = genesis("fibre")
        gentx = app["genutil"]["gen_txs"][0]
        validator = gentx["body"]["messages"][0]
        create = register(
            sender,
            base64.b64decode(validator["pubkey"]["key"]),
            amount=validator["value"]["amount"].encode(),
            minimum=validator["min_self_delegation"].encode(),
            commission=(10, 20, 1),
        )
        signed = sign(
            sk,
            sender,
            seq=1,
            account=0,
            chain=chain,
            timeout=2,
            memo=b"validator",
            messages=[create],
            fee_amount=500000,
        )
        gentx["signatures"] = [base64.b64encode(dict(fields(signed))[3]).decode()]
    key = ec.generate_private_key(ec.SECP256K1())
    who = address(key)
    accounts = app["auth"]["accounts"]
    accounts.append(
        dict(
            accounts[0],
            address=who.decode(),
            account_number="2",
            sequence="0",
            pub_key=None,
        )
    )
    app["bank"]["balances"].append(
        {"address": who.decode(), "coins": [{"amount": "1000000", "denom": "utia"}]}
    )
    supply = app["bank"]["supply"][0]
    supply["amount"] = str(int(supply["amount"]) + 1000000)
    inner_promise = dict(fields(dict(fields(item))[2]))[2]
    promise = dict(fields(inner_promise))
    if chain is not None:
        changed = inner_promise.replace(msg(1, promise[1]), msg(1, chain))
        outer = dict(fields(item))
        content = outer[2].replace(msg(2, inner_promise), msg(2, changed))
        item = msg(1, outer[1]) + msg(2, content)
        inner_promise = changed
    pubkey = dict(fields(promise[8]))[1]
    signer = bech32(new("ripemd160", sha256(pubkey).digest()).digest())
    amount = {"amount": "100000000", "denom": "utia"}
    app["bank"]["balances"].append(
        {"address": bech32(sha256(b"fibre").digest()[:20]).decode(), "coins": [amount]}
    )
    supply["amount"] = str(int(supply["amount"]) + 100000000)
    app["fibre"]["escrow_accounts"] = [
        {"signer": signer.decode(), "balance": amount, "available_balance": amount}
    ]
    if configure:
        configure(app, dict(fields(h[6]))[1])
    req[0] = msg(
        5,
        msg(1, init[1])
        + msg(2, init[2])
        + msg(3, init[3])
        + msg(5, json.dumps(app).encode())
        + num(6, init[6]),
    )

    def make(i, gas=400000, timeout=False, signatures=None, promise_signature=None):
        payload = item.replace(owner, who)
        if promise_signature is not None:
            old = msg(9, promise[9])
            changed = inner_promise.replace(old, msg(9, promise_signature))
            outer = dict(fields(payload))
            fields_ = outer[2].replace(msg(2, inner_promise), msg(2, changed))
            payload = msg(1, outer[1]) + msg(2, fields_)
        if signatures is not None:
            outer = dict(fields(payload))
            inner = dict(fields(outer[2]))
            body = msg(1, who) + msg(2, inner[2])
            payload = msg(1, outer[1]) + msg(
                2, body + b"".join(msg(3, s) for s in signatures)
            )
        if timeout:
            payload = msg(1, b"/celestia.fibre.v1.MsgPaymentPromiseTimeout") + msg(
                2, msg(1, who) + msg(2, dict(fields(dict(fields(item))[2]))[2])
            )
        return sign(
            key,
            who,
            seq=i,
            chain=init[2],
            account=2,
            messages=[payload],
            gas=gas,
            fee_amount=20000,
        )

    return req, block, tx, make


def run():
    req, block, tx, make = fixture()
    h = dict(fields(block))
    txs = [make(i) for i in range(2)]
    header = num(5, 27) + msg(6, h[6])

    def prepare(items):
        return msg(16, num(1, 100000) + b"".join(msg(2, t) for t in items) + header)

    invalid = [make(0, signatures=[b""])]
    probes = [
        prepare(invalid),
        process(invalid, header),
        prepare(txs),
        process(txs, header),
        process(txs[:1], header),
        prepare(txs),
    ]
    req.extend(probes)
    req.extend([msg(20, block.replace(msg(1, tx), msg(1, txs[0]))), msg(11)])
    responses = execute(req)
    for actual, (_, reply, _) in zip(
        responses, oracle(b"".join(map(frame, req))), strict=True
    ):
        expected = next(fields(reply))
        assert actual == expected, (
            actual[0],
            expected[0],
            len(actual[1]),
            len(expected[1]),
            actual[1][:16],
            expected[1][:16],
        )
    assert not values(responses[-8][1], 1)
    assert dict(fields(responses[-7][1]))[1] == 2
    answers = responses[-6:]
    assert answers[0] == answers[3] and values(answers[0][1], 1) == txs[:1]
    assert [dict(fields(x))[1] for _, x in answers[1:3]] == [2, 1]
    assert not dict(fields(values(answers[4][1], 2)[0])).get(1)
    print(
        "Fibre proposal kept one payment, rejected double settlement and rolled back before delivery"
    )


if __name__ == "__main__":
    run()
