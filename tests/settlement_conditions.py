"""Compare ordered packet proofs, acknowledgement sequences and channel closure."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg
from signed_forwarding import escrow, settlement
from signed_scenario import compare


def run(net, kind, code, timeout=False, ordered=True, **kwargs):
    key = Ed25519PrivateKey.generate()
    now = 1750000000000000000

    def configure(g, a, b):
        escrow(g, a, b, key.public_key().public_bytes_raw(), now)
        ch = g["ibc"]["channel_genesis"]
        end = ch["channels"][0]
        if ordered:
            end["ordering"] = "ORDER_ORDERED"
            if kind == "missing-sequence":
                ch["ack_sequences"].pop(0)
            else:
                ch["ack_sequences"][0]["sequence"] = kind if kind.isdigit() else "7"
        if kind.startswith("STATE_"):
            end["state"] = kind
        elif kind == "closed-connection":
            g["ibc"]["connection_genesis"]["connections"][0]["state"] = "STATE_INIT"
        elif kind == "missing-connection":
            end["connection_hops"] = ["connection-55"]

    def scenario(a, b, keys, tx, legacy):
        item = settlement(a, b, key, now, timeout, ordered=ordered, **kwargs)
        return (
            [[], [tx(0, 0, item)]],
            [code],
            lambda h: (
                [msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels"))]
                if h == 2
                else []
            ),
        )

    print(net, kind, timeout, kwargs.get("next_recv"), kwargs.get("on_close"))
    records = compare(net, scenario, configure)
    if ordered and timeout and code == 0:
        assert b"channel_close" in records[3][1]
    return records


def flushing(net, timeout, ordered):
    from protocol import fields
    from signed_scenario import values
    from signed_upgrade_ack import upgrade
    from sync_scenario import reference, seed, serve

    requests = [q for q, _, _ in run(net, "STATE_FLUSHING", 0, timeout, ordered)]
    chain = dict(fields(next(fields(requests[0]))[1]))[2]
    path = b"ports/transfer/channels/channel-0"
    for pending, expires in [
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ]:
        raw = {
            b"channelUpgrades/counterpartyUpgrade/" + path: upgrade(
                b"connection-4", order=1, timeout=1 if expires else 1900000000000000000
            ),
            b"channelUpgrades/upgrades/" + path: upgrade(b"connection-0", order=1),
        }
        if pending:
            raw[b"commitments/" + path + b"/sequences/6"] = bytes(32)
        reqs = (
            seed(chain, requests[:3], raw, 9 if net.startswith("v9") else 10)
            + requests[3:]
        )
        expected = reference(chain, reqs)
        actual = serve(chain, reqs)

        def result(rows):
            return dict(fields(values(next(fields(rows[2]))[1], 2)[0]))

        assert actual == expected, (
            pending,
            expires,
            [(result(rows).get(3), result(rows).get(6)) for rows in (expected, actual)],
        )
        assert result(expected).get(1, 0) == 0
        assert (b"channel_flush_complete" in expected[2]) == (
            not pending and not expires
        )
        assert (b"channel_upgrade_error" in expected[2]) == expires


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind, code in [
            ("7", 0),
            ("6", 21),
            ("8", 21),
            ("missing-sequence", 12),
            ("closed-connection", 6),
            ("missing-connection", 3),
            ("STATE_FLUSHING", 0),
            ("STATE_INIT", 5),
            ("STATE_TRYOPEN", 5),
            ("STATE_CLOSED", 5),
            ("STATE_FLUSHCOMPLETE", 5),
        ]:
            run(net, kind, code)
        run(net, "7", 0, direct_ack=b'{"result":"AQ=="}')
        for close in (False, True):
            for n in (1, 7, 8):
                run(
                    net,
                    "7",
                    0 if n <= 7 else (13 if close else 19),
                    True,
                    next_recv=n,
                    on_close=close,
                )
            run(net, "STATE_FLUSHING", 0, True, on_close=close)

            from settlement_proofs import changed

            run(
                net,
                "7",
                5,
                True,
                on_close=close,
                alter=lambda seq, proof, step=1 + close: (
                    changed(proof) if seq == step else proof
                ),
            )
        for timeout, ordered in ((False, True), (False, False), (True, False)):
            flushing(net, timeout, ordered)
