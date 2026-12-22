"""Prune packet receipts and acknowledgements on a simulated upgraded ICA channel."""

from protocol import fields, msg, num
from signed_scenario import compare, values
from signed_spend import any_msg
from sync_scenario import reference, seed, serve


def prune(sender, limit, port=b"icahost", channel=b"channel-2"):
    return any_msg(
        b"/ibc.core.channel.v1.MsgPruneAcknowledgements",
        msg(1, port) + msg(2, channel) + num(3, limit) + msg(4, sender),
    )


def errors(a, b, keys, tx, legacy):
    cases = [
        tx(0, 0, p)
        for p in [
            prune(a, 0),
            prune(a, 1, b"x"),
            prune(a, 1, channel=b"bad"),
            prune(a, 5),
        ]
    ]
    return [[], cases], [38, 2, 18, 41], lambda h: []


def upgraded(net, voted=False):
    def scenario(a, b, keys, tx, legacy):
        cases = [[]] + [[tx(0, i, prune(a, n))] for i, n in enumerate([4, 20, 2])]
        return cases, [41] * 3, lambda h: []

    if voted:
        from gov_payouts import run

        baseline = run(net, "prune")
    else:
        baseline = compare(net, scenario)
    reqs = [q for q, _, _ in baseline]
    chain = dict(fields(next(fields(reqs[0]))[1]))[2]
    path = b"ports/icahost/channels/channel-2"
    records = {
        b"pruningSequenceStart/" + path: (1).to_bytes(8),
        b"recvStartSequence/" + path: (15).to_bytes(8),
    }
    for seq in [1, 4, 5, 14, 15]:
        for prefix, v in [(b"acks/", bytes([seq]) * 32), (b"receipts/", b"\x01")]:
            records[prefix + path + f"/sequences/{seq}".encode()] = v
    requests = seed(chain, reqs[:3], records, 9 if net.startswith("v9") else 10)
    for q in reqs[3:]:
        requests.append(q)
        if next(fields(q))[0] == 11:
            for method in [b"PacketAcknowledgement", b"PacketReceipt"]:
                for n in [1, 4, 5, 14, 15]:
                    data = msg(1, b"icahost") + msg(2, b"channel-2") + num(3, n)
                    requests.append(
                        msg(
                            6,
                            msg(1, data)
                            + msg(2, b"/ibc.core.channel.v1.Query/" + method),
                        )
                    )
    expected = reference(chain, requests)
    actual = serve(chain, requests)
    reports = []
    passed = []
    receipts = []
    for i, (q, r, got) in enumerate(zip(requests, expected, actual, strict=True)):
        assert got == r, (i, got[:145], r[:145])
        if voted:
            if next(fields(q))[0] == 20:
                for tag, event in fields(next(fields(r))[1]):
                    if tag == 1 and b"active_proposal" in event:
                        passed.append(b"proposal_passed" in event)
            if b"/ibc.core.channel.v1.Query/PacketReceipt" in q:
                body = dict(fields(next(fields(r))[1])).get(7, b"")
                receipts.append(bool(dict(fields(body)).get(2)))
            continue
        if next(fields(q))[0] == 20:
            result = dict(fields(values(next(fields(r))[1], 2)[0]))
            assert not result.get(1), result
            resp = dict(fields(values(result[2], 2)[0])).get(2, b"")
            reports.append(dict(fields(resp)))
    if voted:
        assert passed == [False, True, True, True], passed
        rows = [receipts[i : i + 5] for i in range(0, len(receipts), 5)]
        assert (
            rows[2] == [True] * 5
            and rows[5] == [False, False, True, True, True]
            and rows[8] == rows[11] == [False] * 4 + [True]
        ), rows
        return
    assert reports == [{1: 4, 2: 10}, {1: 10}, {}]
    del records[b"recvStartSequence/" + path]
    missing = (
        seed(chain, reqs[:3], records, 9 if net.startswith("v9") else 10) + reqs[3:5]
    )
    expected = reference(chain, missing)
    assert serve(chain, missing) == expected
    assert dict(fields(values(next(fields(expected[-2]))[1], 2)[0]))[1] == 42


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        compare(net, errors)
        upgraded(net)
        upgraded(net, True)
