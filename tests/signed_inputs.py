"""Separate ante signer extraction from the keeper's one-input rule."""

from protocol import fields, msg
from signed_multiple import transaction
from signed_redelegation import history
from signed_scenario import compare
from signed_spend import any_msg, coin
from test_bank import send


def multi(to, *inputs):
    def row(addr):
        return msg(1, addr) + msg(2, coin(1))

    return any_msg(
        b"/cosmos.bank.v1beta1.MsgMultiSend",
        b"".join(msg(1, row(addr)) for addr in inputs) + msg(2, row(to)),
    )


def run(net):
    chain = dict(fields(next(fields(history(net)[0]))[1]))[2]

    def scenario(a, b, keys, tx, legacy):
        invalid = [(4, multi(b)), (4, multi(b, a, b)), (4, multi(b, b, a))]
        for addr in [b"", b"bad", b"celestia1x", b" "]:
            invalid.extend([(1, multi(b, addr)), (1, send(addr, b, 1))])
        cases = [[tx(0, 0, item) for _, item in invalid]]
        codes = [code for code, _ in invalid]
        cases.append(
            [
                tx(0, 0, multi(b, a, a)),
                tx(0, 1, multi(b, a.upper())),
                tx(0, 2, send(a.upper(), b, 1)),
            ]
        )
        codes.extend([9, 0, 0])
        seq = [3, 0]
        for senders, payer, items, want in [
            ([0, 1], None, [multi(a, a, b)], 9),
            ([1, 0], None, [multi(a, b, a)], 9),
            ([1, 0], 0, [send(b, a, 10), multi(b, b, a)], 9),
            ([0], 1, [multi(b, a, a)], 9),
            ([], 1, [multi(b)], 2),
            ([0, 1], None, [multi(b, a), send(b, a, 2)], 0),
        ]:
            signed = transaction(
                keys,
                [a, b],
                senders,
                payer,
                seq,
                messages=items,
                chain=chain,
                first_account=2,
                fee_amount=10000,
            )
            cases.append([signed])
            codes.append(want)
            for i in set(senders + ([] if payer is None else [payer])):
                seq[i] += 1
        return cases, codes, lambda h: []

    compare(net, scenario)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
