"""In-flight ICS20 forwarding records, proofs and post-state-sync execution."""

import json
from import_channels import encoded
from protocol import msg, num, fields, oracle, frame
from signed_check import execute
from signed_scenario import compare
from sync_scenario import reference, serve

PFM = "packetfowardmiddleware"
KEYS = [f"channel-2/transfer/{i}" for i in (9, 10, 100)]


def configure(g, a, b):
    records = {}
    for i, k in enumerate(KEYS):
        records[k] = dict(
            original_sender_address=a.decode(),
            refund_channel_id="channel-3",
            refund_port_id="transfer",
            packet_src_channel_id="channel-8",
            packet_src_port_id="transfer",
            packet_timeout_timestamp="1800000000000000000",
            packet_timeout_height="1-101",
            packet_data=encoded(b'{"amount":"1234"}'),
            refund_sequence=str(4 + i),
            retries_remaining=i - 1,
            timeout="5000000000",
            nonrefundable=i == 2,
        )
    g[PFM] = dict(in_flight_packets=records)


def scenario(a, b, keys, tx, legacy):
    def queries(h):
        return [
            msg(
                6,
                msg(1, k.encode())
                + msg(2, f"/store/{PFM}/key".encode())
                + num(3, h)
                + num(4, 1),
            )
            for k in KEYS + ["missing"]
        ]

    return [[], [], []], [], queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario, configure)
        reqs = [q for q, _, _ in records]
        init = dict(fields(next(fields(reqs[0]))[1]))
        chain = init[2]
        export = serve(chain, reqs[:3] + [msg(12), msg(14, num(1, 1) + num(2, 3))])
        meta, chunk = [dict(fields(next(fields(x))[1]))[1] for x in export[-2:]]
        root = dict(fields(next(fields(export[1]))[1]))[5]
        requests = [
            msg(
                13, msg(1, meta) + msg(2, root) + num(3, 9 if net == "v9-empty" else 10)
            ),
            msg(15, msg(2, chunk)),
            *reqs[7:],
        ]
        assert reference(chain, requests) == serve(chain, requests)
        for variant in ({}, dict(in_flight_packets=None)):
            g = json.loads(init[5])
            g[PFM] = variant
            q = msg(
                5,
                msg(1, init[1])
                + msg(2, init[2])
                + msg(3, init[3])
                + msg(5, json.dumps(g).encode())
                + num(6, init[6]),
            )
            expected = next(fields(oracle(frame(q))[0][1]))
            got = execute([q])[0]
            assert expected[0] == 1 and expected == got, (expected, got)
