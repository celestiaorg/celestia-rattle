"""Compare channel and packet ValidateBasic order and ante rollback."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg


def scenario(a, b, keys, tx, legacy):
    items = []
    codes = []

    def add(name, signer, body, code):
        items.append(
            tx(
                0,
                0,
                any_msg(
                    b"/ibc.core.channel.v1.Msg" + name.encode(), body + msg(signer, a)
                ),
            )
        )
        codes.append(code)

    proof = msg(2, b"x")
    ack = msg(3, b"y")
    ports = msg(2, b"transfer") + msg(4, b"transfer")
    src = ports + msg(3, b"channel-5")
    ids = src + msg(5, b"channel-3")
    for name, signer, extra in [
        ("RecvPacket", 4, proof),
        ("Timeout", 5, proof + num(4, 1)),
        ("TimeoutOnClose", 6, proof + ack + num(5, 1)),
        ("Acknowledgement", 5, proof + ack),
    ]:
        add(name, signer, b"", 1 if name == "TimeoutOnClose" else 2)
        for packet, code in [
            (b"", 2),
            (msg(2, b"transfer"), 2),
            (ports, 2),
            (src, 2),
            (ids, 13),
            (num(1, 1) + ids, 13),
            (num(1, 1) + ids + num(8, 1), 13),
            (num(1, 1) + ids + msg(7, num(1, 1)), 13),
        ]:
            add(name, signer, msg(1, packet) + extra, code)
    add("Timeout", 5, proof, 1)
    add("TimeoutOnClose", 6, num(5, 1), 2)
    add("TimeoutOnClose", 6, proof + num(5, 1), 2)
    add("Acknowledgement", 5, ack, 16)
    port = msg(1, b"transfer")
    channel = msg(2, b"channel-2")
    for name, signer in [
        ("OpenAck", 7),
        ("OpenConfirm", 5),
        ("CloseInit", 3),
        ("CloseConfirm", 5),
    ]:
        add("Channel" + name, signer, b"", 2)
        add("Channel" + name, signer, port, 18)
        if name != "CloseInit":
            add("Channel" + name, signer, port + channel, 2)
    add("ChannelOpenAck", 7, port + channel + msg(3, b"channel-3"), 2)
    add("ChannelOpenTry", 7, port + channel, 18)
    add("ChannelOpenTry", 7, port, 2)
    add("ChannelOpenTry", 7, port + msg(5, b"x"), 5)
    add("ChannelOpenTry", 7, port + msg(3, num(1, 2)) + msg(5, b"x"), 2)
    state = num(1, 1)
    ordered = state + num(2, 2)
    for body, code in [
        (b"", 5),
        (num(1, 9), 5),
        (state + msg(3, channel), 7),
        (state, 6),
        (ordered, 15),
        (ordered + msg(4, b"bad"), 2),
        (ordered + msg(4, b"connection-3"), 2),
    ]:
        add("ChannelOpenInit", 3, port + msg(2, body), code)
    return [items[i : i + 5] for i in range(0, len(items), 5)], codes, lambda h: []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
