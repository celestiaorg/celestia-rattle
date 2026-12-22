"""Only decodable JSON acknowledgements must match canonical JSON bytes."""

from packet_noop import configure, packet
from protocol import msg
from signed_scenario import compare

canonical = [
    b"{}",
    b'{"result":null}',
    b'{"result":""}',
    b'{"result":"AQ=="}',
    b'{"error":""}',
    rb'{"error":"\u003c\u0026\u003e"}',
]
opaque = [
    rb'{"error":"\q"}',
    b'{"result":[true]}',
    b'{"result":[1e2]}',
    b"x",
    b"[]",
    b'{"response":{}}',
    b'{"other":"x"}',
    b'{"result":"!"}',
    b'{"result":"AQ"}',
    b'{"error":true}',
    b'{"result":[256]}',
]
changed = [
    rb'{"error":"\ud800"}',
    rb'{"error":"\udc11"}',
    rb'{"error":"\ud83d\udcca"}',
    b'{"error":"\xff"}',
    b'{"result":[null,2,255]}',
    b'nulltrue',
    b" null",
    b" {}",
    b"{}more",
    b'{"response":null}',
    b'{"error":null}',
    b'{"result":[0,1]}',
    b'{"error":"<&>"}',
    b'{"result":"AR=="}',
    rb'{"result":"AQ\n=="}',
    b'{"result":null,"error":"x"}',
    rb'{"\u0065rror":"hi"}',
    b'{"error":"a","error":"b"}',
    b'{"error":"x"}\n',
]


def scenario(a, b, keys, tx, legacy):
    items = [packet(a, b"Acknowledgement", 7, v) for v in canonical + opaque + changed]
    items.append(packet(a, b"Acknowledgement", 11, changed[1]))
    codes = [13] * (len(canonical) + len(opaque)) + [16] * len(changed) + [0]
    signed = [tx(0, i, it) for i, it in enumerate(items)]

    def checks(h):
        if h != 1:
            return []
        return [msg(8, msg(1, tx(0, 0, it))) for it in items]

    return [[]] + [signed[i : i + 4] for i in range(0, len(items), 4)], codes, checks


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
