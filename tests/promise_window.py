"""Compare delivery immediately around both signed Fibre time boundaries."""

from proposal_fibre import fixture
from protocol import fields, frame, msg, num, oracle
from signed_check import execute


def run():
    req, block, original, make = fixture()
    item = dict(fields(dict(fields(original))[1]))[1]
    promise = dict(fields(dict(fields(item))[2]))[2]
    created = dict(fields(dict(fields(promise))[7]))
    base = created[1] * 10**9 + created.get(2, 0)
    # Keep block times increasing when testing the 10-minute future skew.
    early = []
    for request in req:
        tag, data = next(fields(request))
        if tag in (5, 20):
            field = 1 if tag == 5 else 6
            timestamp = dict(fields(data))[field]
            sec = dict(fields(timestamp))[1]
            shifted = timestamp.replace(num(1, sec), num(1, sec - 700), 1)
            request = msg(
                tag, data.replace(msg(field, timestamp), msg(field, shifted), 1)
            )
        early.append(request)
    old = msg(6, dict(fields(block))[6])
    for delta, timeout, code in [
        (-600000000001, False, 18),
        (-600000000000, False, 0),
        (29999999999, False, 0),
        (30000000000, False, 18),
        (29999999999, True, 18),
        (30000000000, True, 0),
        (59999999999, True, 0),
        (60000000000, True, 18),
    ]:
        sec, nanos = divmod(base + delta, 10**9)
        new = msg(6, num(1, sec) + num(2, nanos))
        tx = make(0, timeout=timeout)
        body = block.replace(old, new).replace(msg(1, original), msg(1, tx))
        requests = (early if delta < 0 else req) + [msg(20, body), msg(11)]
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)

        def result(rows):
            return dict(fields(dict(fields(rows[-2][1]))[2]))

        r = result(expected)
        a = result(actual)
        assert r.get(1, 0) == code and actual == expected, (
            delta,
            timeout,
            r.get(3),
            a.get(3),
            r.get(1),
            a.get(1),
        )
    print(
        "Matched eight signed payment and timeout deliveries at nanosecond boundaries"
    )


if __name__ == "__main__":
    run()
