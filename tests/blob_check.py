"""Blob attachment errors precede ante and leave the sender sequence available."""

from protocol import fields, msg, num
from signed_scenario import compare
from test_payment import sample
from test_bank import A, send


def scenario(a, b, keys, tx, legacy):
    def parts(**kw):
        w = dict(fields(sample(**kw)))
        anymsg = dict(fields(dict(fields(w[1]))[1]))[1]
        return anymsg.replace(A, a), w[2]

    item, blob = parts()

    def wrap(*items, attachments=(blob,), seq=0):
        return (
            msg(1, tx(0, seq, *items))
            + b"".join(msg(2, data) for data in attachments)
            + msg(3, b"BLOB")
        )

    bank = send(a, b, 1)
    wrong, other = parts(version=1)
    bad = [
        wrap(bank),
        wrap(parts(declared=1)[0], attachments=(other,)),
        wrap(parts(declared=1)[0], attachments=(parts(namespace=301)[1],)),
        wrap(item, bank),
        wrap(item, item),
        wrap(parts(declared=480)[0]),
        wrap(item, attachments=(blob, blob)),
        wrap(item, attachments=(parts(namespace=301)[1],)),
        wrap(item, attachments=(blob.replace(b"A" * 479, b"B" * 479),)),
        wrap(item, attachments=(blob.replace((300).to_bytes(28, "big"), bytes(28)),)),
        wrap(wrong, attachments=(other,)),
        wrap(wrong),
        wrap(item.replace((300).to_bytes(29, "big"), bytes(29))),
    ]

    def probes(h):
        if h == 1:
            unknown = [
                msg(8, msg(1, t) + num(2, kind))
                for kind in (2, 2**64 - 1)
                for t in (tx(0, 0, bank), tx(0, 0, item), wrap(item), wrap(bank))
            ]
            return unknown + [msg(8, msg(1, t)) for t in bad + [wrap(item)]]
        return [msg(8, msg(1, bad[h - 2]) + num(2, 1))]

    return [[] for _ in range(len(bad) + 1)], [], probes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
