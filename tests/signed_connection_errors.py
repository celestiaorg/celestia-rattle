"""Compare connection handshake validation before the signer sequence changes."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg


def scenario(a, b, keys, tx, legacy):
    items = []
    codes = []

    def add(name, body, code):
        signer = {"Init": 5, "Try": 12, "Ack": 10, "Confirm": 4}[name]
        items.append(
            tx(
                0,
                0,
                any_msg(
                    b"/ibc.core.connection.v1.MsgConnectionOpen" + name.encode(),
                    body + msg(signer, a),
                ),
            )
        )
        codes.append(code)

    client = msg(1, b"07-tendermint-1")
    conn = msg(1, b"connection-2")
    remote = msg(2, b"connection-3")
    version = msg(1, b"1") + msg(2, b"ORDER_ORDERED")
    for name in ["Init", "Try"]:
        add(name, msg(1, b"09-localhost"), 10)
        add(name, msg(1, b"client"), 2)
        add(name, client, 2)
    add("Init", client + msg(2, remote), 7)
    add("Init", client + msg(2, client), 7)
    add("Try", remote, 11)
    attempt = client + msg(4, client + remote)
    add("Try", attempt, 10)
    add("Try", attempt + msg(6, version), 2)
    add("Try", attempt + msg(6, version) + msg(8, b"x"), 7)
    for name in ["Confirm", "Ack"]:
        for bad in [
            b"connection-",
            b"connection-18446744073709551616",
            b"connection-+2",
            b"channel-33",
        ]:
            add(name, msg(1, bad), 11)
        add(name, conn, 2)
    add("Ack", conn + remote, 9)
    add("Ack", conn + remote + msg(3, version), 2)
    for bad in [b"", msg(1, b" "), version + msg(2, b" ")]:
        add("Init", client + msg(3, bad), 9)
        add("Try", attempt + msg(6, version) + msg(6, bad), 9)
        add("Ack", conn + remote + msg(3, bad), 9)
    return [items[i : i + 5] for i in range(0, len(items), 5)], codes, lambda h: []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
