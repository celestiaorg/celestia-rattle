"""IBC callbacks write error acknowledgements while retaining the receipt."""

from receive_tokens import run
from signed_check import bech32
from hashlib import sha256
from signed_forwarding import data
import json


def examples(a, b):
    def packet(**kwargs):
        item = json.loads(data(a, b))
        item.update(kwargs)
        return json.dumps(item).encode()

    blocked = bech32(sha256(b"mint").digest()[:20]).decode()
    return [
        b"x",
        b"{}",
        b'{"amount":0}',
        b"null",
        packet(extra="x"),
        packet(amount="0"),
        packet(amount="-17"),
        packet(amount="no"),
        packet(amount="9" * 90),
        packet(sender=" "),
        packet(receiver=""),
        packet(denom=""),
        packet(denom="transfer/channel-1/"),
        packet(receiver="bad"),
        packet(denom="transfer/channel-8/utia"),
        packet(sender="Hi 💫", memo="note\nline"),
        packet(denom="transfer/channel-88/uatom"),
        packet(denom="factory/owner/sub"),
        packet(amount="0123"),
        packet(amount="+123"),
        packet(receiver=blocked),
        packet(receiver=blocked, denom="transfer/channel-8/utia"),
        packet(denom="a/channel-1/utia"),
        packet(denom="bad port/channel-1/utia"),
        packet(denom="transfer/channel-8/factory/owner/sub"),
        packet(denom="transfer/channel-8/custom/channel-2/utia"),
        packet(amount="0x100"),
        packet(denom="transfer/channel-8/transfer/channel-3/utia"),
        packet(receiver=bech32(bytes(20)).decode()),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, variants=examples)
        run(
            net,
            variants=lambda a, b: [
                data(a, b).replace(b"utia", b"transfer/channel-8/xy")
            ],
            codes=[111222],
        )
        run(net, variants=lambda a, b: [data(a, b)], disabled=True)
