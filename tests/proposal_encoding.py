"""Legacy Fill re-encodes BLOB fields after validating the SDK transaction."""

from proposal_limits import process
from protocol import fields, msg, num
from signed_gas import blobs
from signed_scenario import compare
from test_payment import sample


def scenario(a, b, keys, tx, legacy):
    sdk = tx(0, 0, blobs(a, 479))
    item = dict(fields(sample(479)))[2]
    tx_field = msg(1, sdk)
    data = msg(2, item)
    marker = msg(3, b"BLOB")
    canonical = tx_field + data + marker
    variants = [
        canonical,
        data + tx_field + marker,
        marker + tx_field + data,
        msg(1, b"ignored") + canonical,
        canonical + marker,
        msg(3, b"OTHER") + canonical,
        canonical + num(4, 1),
        canonical + msg(9, b"other"),
    ]
    for x in [
        item + num(3, 0),
        item + num(4, 0),
        item + msg(5),
        item + msg(6, b"ignored"),
        item + num(8, 100),
        msg(1, b"a" * 28) + item,
        msg(2, b"ignored") + item,
        b"".join(msg(k, v) for k, v in reversed(list(fields(item)))),
    ]:
        variants.append(tx_field + msg(2, x) + marker)
    header = num(5, 2)
    probes = []
    for raw in variants:
        probes.append(msg(16, num(1, 10000000) + msg(2, raw) + header))
        probes.append(process([raw], header))
    return [[], [canonical]], [0], lambda h: probes if h == 1 else []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
