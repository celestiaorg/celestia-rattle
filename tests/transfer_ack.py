"""ICS20 callback events and refunds for authenticated acknowledgements."""

from signed_forwarding import run
from protocol import fields


def check(net):
    for ack, code in [
        (b'{"result":"AAEC/w=="}', 0),
        (b'{"result":""}', 0),
        (b"{}", 0),
        (b'{"error":"failed"}', 0),
        (rb'{"error":"line\n\u003c\u0026"}', 0),
        ('{"error":"é"}'.encode(), 0),
        (b'{"result":null}', 12),
        (b'{"unknown":"x"}', 6),
        (b'{"result":"AQ"}', 6),
        (b'{"result":[256]}', 6),
        (b'{"result":[true]}', 6),
        (b'{"result":{}}', 6),
        (b'{"error":true}', 6),
        (b'{"response":{}}', 6),
        (b"x", 6),
        (b"  ", 6),
        (b"{", 6),
        (b'{"result":[1,]}', 6),
        (rb'{"error":"bad\q"}', 6),
        (rb'{"result":"bad\u123x"}', 6),
        (b'{"result":"AQ=="} trailing', 16),
        (b'{"result":"AQ==","result":"Ag=="}', 16),
        (b'{"result":[1]}', 16),
    ]:
        records = run(net, False, False, direct_ack=ack, expected=code)
        balances = [
            dict(fields(next(fields(r))[1]))[7]
            for q, r, _ in records
            if next(fields(q))[0] == 6
        ]
        assert (b"1007000" in balances[-2]) == (
            code == 0 and ack.startswith(b'{"error"')
        )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        check(net)
