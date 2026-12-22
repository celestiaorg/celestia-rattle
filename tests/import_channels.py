"""Resume IBC connections and both ordered and unordered packet histories."""

from base64 import b64encode
from protocol import fields, msg
from signed_scenario import compare
from packet_queries import queries


def encoded(value):
    return b64encode(value).decode()


def configure(g, a, b):
    ibc = g["ibc"]
    client = "07-tendermint-0"
    ibc["client_genesis"]["clients_metadata"] = [
        dict(
            client_id=client,
            client_metadata=[
                dict(
                    key=encoded(b"consensusStates/1-2/processedTime"),
                    value=encoded(bytes(range(8))),
                )
            ],
        )
    ]
    conn = dict(
        id="connection-0",
        client_id=client,
        versions=[dict(identifier="1", features=["ORDER_ORDERED", "ORDER_UNORDERED"])],
        state="STATE_OPEN",
        counterparty=dict(
            client_id="07-tendermint-7",
            connection_id="connection-4",
            prefix=dict(key_prefix=encoded(b"ibc")),
        ),
        delay_period="1000",
    )
    ibc["connection_genesis"].update(
        next_connection_sequence="1",
        connections=[conn],
        client_connection_paths=[dict(client_id=client, paths=["connection-0"])],
    )
    ch = ibc["channel_genesis"]
    ch["next_channel_sequence"] = "2"
    for i, order in enumerate(["ORDER_UNORDERED", "ORDER_ORDERED"]):
        ids = dict(port_id="transfer", channel_id=f"channel-{i}")
        ch.setdefault("channels", []).append(
            dict(
                ids,
                state="STATE_OPEN",
                ordering=order,
                counterparty=dict(port_id="transfer", channel_id=f"channel-{i + 8}"),
                connection_hops=["connection-0"],
                version="ics20-1",
                upgrade_sequence="35",
            )
        )
        for key, n in [("send", 8), ("recv", 5), ("ack", 2)]:
            ch.setdefault(key + "_sequences", []).append(dict(ids, sequence=str(n)))
        for name, n in [("commitments", 7), ("receipts", 2), ("acknowledgements", 1)]:
            ch.setdefault(name, []).append(
                dict(ids, sequence=str(n), data=encoded(bytes([n + i]) * 32))
            )


def scenario(a, b, keys, tx, legacy):
    return (
        [[], []],
        [],
        lambda h: [msg(6, msg(1, data) + msg(2, path)) for path, data in queries()],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario, configure)
        results = [
            dict(fields(next(fields(r))[1])).get(7, b"")
            for q, r, _ in records
            if next(fields(q))[0] == 6
        ]
        assert any(b"ics20-1" in r for r in results)
        assert all(any(bytes([n]) * 32 in r for r in results) for n in (1, 2, 7, 8))
