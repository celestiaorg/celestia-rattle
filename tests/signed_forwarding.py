"""Sign solo-machine proofs for acknowledgements and timeouts of forwarded packets."""

from hashlib import sha256
import json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from import_channels import configure as channels, encoded
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg
from protocol import msg, num, fields


def data(sender, receiver, amount=17000):
    return json.dumps(
        dict(
            denom="utia",
            amount=str(amount),
            sender=sender.decode(),
            receiver=receiver.decode(),
        ),
        separators=(",", ":"),
    ).encode()


def setup(g, a, b, pub, now, amount=17000, payload=data):
    channels(g, a, b)
    ibc = g["ibc"]
    client = "06-solomachine-0"
    cs = {
        "@type": "/ibc.lightclients.solomachine.v3.ClientState",
        "sequence": "1",
        "consensus_state": dict(
            public_key={
                "@type": "/cosmos.crypto.ed25519.PubKey",
                "key": encoded(pub),
            },
            diversifier="tester",
            timestamp=str(now),
        ),
    }
    ibc["client_genesis"].update(
        clients=[dict(client_id=client, client_state=cs)], next_client_sequence="1"
    )
    conn = ibc["connection_genesis"]
    conn["connections"][0].update(client_id=client, delay_period="0")
    conn["client_connection_paths"][0]["client_id"] = client
    ch = ibc["channel_genesis"]
    ch["channels"][1]["ordering"] = "ORDER_UNORDERED"
    ch["commitments"][0]["data"] = encoded(
        sha256(
            (1700000000000000000).to_bytes(8)
            + bytes(16)
            + sha256(payload(a, b, amount)).digest()
        ).digest()
    )
    owners = []
    for i in range(2):
        path = f"capabilities/ports/transfer/channels/channel-{i}"
        owners.append(
            dict(
                index=str(i + 1),
                index_owners=dict(
                    owners=[dict(module=m, name=path) for m in ["ibc", "transfer"]]
                ),
            )
        )
    g["capability"].update(owners=owners, index="3")


def settlement(
    a,
    b,
    key,
    now,
    timeout,
    amount=17000,
    direct_ack=None,
    on_close=False,
    alter=None,
    signer=None,
    ordered=False,
    next_recv=1,
    payload=data,
):
    if signer is None:
        signer = a
    packet = (
        num(1, 7)
        + msg(2, b"transfer")
        + msg(3, b"channel-0")
        + msg(4, b"transfer")
        + msg(5, b"channel-8")
        + msg(6, payload(a, b, amount))
        + msg(7)
        + num(8, 1700000000000000000)
    )

    def proof(seq, path, value=b""):
        time = now + seq
        doc = num(1, seq) + num(2, time) + msg(3, b"tester") + msg(4, path)
        if value:
            doc += msg(5, value)
        proof = msg(1, msg(1, num(1, 1) + msg(2, key.sign(doc)))) + num(2, time)
        return alter(seq, proof) if alter else proof

    channel = b"/ports/transfer/channels/channel-8"
    suffix = channel + b"/sequences/7"
    ack = b'{"error":"test failure"}' if direct_ack is None else direct_ack

    def unreceived(seq):
        if ordered:
            return proof(
                seq, b"nextSequenceRecv" + channel, next_recv.to_bytes(8, "big")
            )
        return proof(seq, b"receipts" + suffix)

    if on_close:
        assert timeout
        counterparty = msg(1, b"transfer") + msg(2, b"channel-0")
        closed = (
            num(1, 4)
            + num(2, 2 if ordered else 1)
            + msg(3, counterparty)
            + msg(4, b"connection-4")
            + msg(5, b"ics20-1")
            + num(6, 35)
        )
        close = proof(1, b"channelEnds" + channel, closed)
        absence = unreceived(2)
        body = (
            msg(2, absence)
            + msg(3, close)
            + msg(4, num(2, 1))
            + num(5, next_recv)
            + msg(6, signer)
            + num(7, 35)
        )
        name = b"TimeoutOnClose"
    elif timeout:
        absence = unreceived(1)
        body = msg(2, absence) + msg(3, num(2, 1)) + num(4, next_recv) + msg(5, signer)
        name = b"Timeout"
    else:
        received = proof(1, b"acks" + suffix, sha256(ack).digest())
        body = msg(2, ack) + msg(3, received) + msg(4, num(2, 1)) + msg(5, signer)
        name = b"Acknowledgement"
    return any_msg(b"/ibc.core.channel.v1.Msg" + name, msg(1, packet) + body)


def escrow(g, a, b, pub, now, amount=17000, payload=data):
    setup(g, a, b, pub, now, amount, payload)
    deposit = amount + 33000
    bank = g["bank"]
    escrow = bech32(sha256(b"ics20-1\0transfer/channel-0").digest()[:20])
    bank["balances"].append(
        dict(address=escrow.decode(), coins=[dict(denom="utia", amount=str(deposit))])
    )
    bank["supply"][1]["amount"] = str(int(bank["supply"][1]["amount"]) + deposit)
    g["transfer"]["total_escrowed"] = [dict(denom="utia", amount=str(deposit))]


def run(
    net,
    timeout,
    nonrefundable,
    fallback=False,
    retries=-1,
    expired=False,
    amount=17000,
    direct_ack=None,
    expected=0,
    sweep=False,
    on_close=False,
    alter=None,
    payload=data,
    customize=None,
    ack=None,
    channels=None,
    forwarded=True,
    **recording,
):
    now = 1800000000000000000 if expired else 1750000000000000000
    key = Ed25519PrivateKey.from_private_bytes(bytes(32))
    pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    def configure(g, a, b):
        escrow(g, a, b, pub, now, amount, payload)
        if channels:
            channels(g["ibc"]["channel_genesis"]["channels"])
        if direct_ack is not None or not forwarded:
            return
        original = data(a, b"not-local" if fallback else b, amount)
        record = dict(
            original_sender_address=a.decode(),
            refund_channel_id="channel-1",
            refund_port_id="transfer",
            packet_src_channel_id="channel-9",
            packet_src_port_id="transfer",
            packet_timeout_timestamp="1700000000000000000",
            packet_timeout_height="0-0",
            packet_data=encoded(original),
            refund_sequence="4",
            retries_remaining=retries,
            timeout="5000000000",
            nonrefundable=nonrefundable,
        )
        if customize:
            customize(g, record, a, b)
        g["packetfowardmiddleware"] = dict(
            in_flight_packets={"channel-0/transfer/7": record}
        )

    make = None

    def scenario(a, b, keys, tx, legacy):
        nonlocal make
        item = settlement(
            a,
            b,
            key,
            now,
            timeout,
            amount,
            ack or direct_ack,
            on_close,
            alter,
            payload=payload,
        )

        if sweep:

            def make(limit):
                return tx(0, 0, item, gas=limit)

            return [[], []], [], lambda h: []

        def queries(h):
            # Success reserves the sequence and removes the staged commitment.
            # Failure must allow the same transaction to be retried unchanged.
            checks = []
            if h == 1:
                checks.append(msg(8, msg(1, tx(0, 0, item))))
                checks.append(
                    msg(
                        8,
                        msg(1, tx(0, 0 if expected or expired else 1, item))
                        + num(2, 1),
                    )
                )
            return checks + [
                msg(
                    6,
                    msg(1, msg(1, addr) + msg(2, b"utia"))
                    + msg(2, b"/cosmos.bank.v1beta1.Query/Balance"),
                )
                for addr in (a, b)
            ]

        return [[], [tx(0, 0, item)], []], [5 if expired else expected], queries

    records = compare(net, scenario, configure, **recording)
    if recording:
        return records
    if sweep:
        from gas_steps import second_block

        return second_block(
            net,
            direct_ack
            or ("timeout on close" if on_close else "timeout" if timeout else "refund"),
            records,
            make,
            limit=64000,
        )
    if direct_ack is not None or alter or customize or payload is not data:
        return records
    values = [
        dict(fields(next(fields(r))[1]))[7]
        for q, r, _ in records
        if next(fields(q))[0] == 6
    ]
    assert (str(1000000 + amount).encode() in values[-1]) == (
        nonrefundable and not fallback and retries <= 0
    )


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        run(net, True, True, on_close=True)
        run(net, True, True, retries=2)
        run(net, True, True, retries=2, expired=True)
        for timeout in (False, True):
            for nonrefundable, fallback in [
                (False, False),
                (True, False),
                (True, True),
            ]:
                run(net, timeout, nonrefundable, fallback)
