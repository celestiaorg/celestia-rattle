"""Check invalid channel upgrades before fee collection and signature checks."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg


def scenario(a, b, keys, tx, legacy):
    items = []
    codes = []
    ids = msg(1, b"icahost") + msg(2, b"channel-2")

    def add(name, body, code, header=ids):
        signer = {
            "Ack": 7,
            "Confirm": 8,
            "Try": 9,
            "Timeout": 6,
            "Cancel": 6,
            "Open": 7,
        }[name]
        items.append(
            tx(
                0,
                0,
                any_msg(
                    b"/ibc.core.channel.v1.MsgChannelUpgrade" + name.encode(),
                    header + body + msg(signer, a),
                ),
            )
        )
        codes.append(code)

    order = num(1, 2)
    hop = msg(2, b"connection-2")
    version = msg(3, b"ics27-1")
    fields = order + hop + version
    for name in ("Try", "Ack", "Confirm", "Timeout", "Cancel", "Open"):
        add(name, b"", 2, msg(1, b"x") + msg(2, b"channel-1"))
        add(name, b"", 18, msg(1, b"icahost") + msg(2, b"channel-"))
    for f, code in [
        (b"", 6),
        (num(1, 7), 6),
        (order, 15),
        (order + hop + hop + version, 15),
        (order + hop + msg(3, b" "), 24),
        (fields, 28),
    ]:
        up = msg(1, f)
        add("Ack", msg(3, up) + msg(4, b"x") + msg(5, b"y"), code)
        add("Confirm", num(3, 6) + msg(4, up) + msg(5, b"x") + msg(6, b"y"), code)
        add("Try", msg(3, b"connection-1") + msg(4, f), 29 if code == 28 else code)
    add("Try", b"", 28)
    for data, code in [
        (b"", 2),
        (num(3, 2) + msg(5, b"x"), 5),
        (num(3, 3) + msg(5, b"x"), 29),
    ]:
        add("Open", data, code)
    add("Confirm", num(3, 3), 5)
    add("Confirm", num(3, 5), 2)
    add("Confirm", num(3, 5) + msg(5, b"x"), 2)
    add("Ack", b"", 2)
    add("Ack", msg(4, b"x"), 2)
    add("Timeout", b"", 2)
    add("Timeout", msg(3, num(1, 4)) + msg(4, b"x"), 5)
    return [items[i : i + 5] for i in range(0, len(items), 5)], codes, lambda h: []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
