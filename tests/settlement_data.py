"""Settle a committed ICS-20 packet with noncanonical JSON string encodings."""

import json
from unittest.mock import patch

from signed_forwarding import data, run


def check(net, mode, timeout=False, close=False, code=0):
    def payload(a, b, amount):
        fields = json.loads(data(a, b, amount))
        if mode == "escaped":
            fields.update(receiver='outside"\\\n😄<&>', memo="text\n𝄞<>&")
            return (
                json.dumps(fields)
                .replace("utia", r"u\u0074ia")
                .replace("celestia", r"ce\u006cestia")
                .replace("sender", r"s\u0065nder")
                .encode()
            )
        if mode == "extra":
            fields["unknown"] = True
        if mode == "types":
            fields["amount"] = 42
        if mode == "amount":
            fields["amount"] = "wrong"
        if mode in ("-1", "0", "0x4268"):
            fields["amount"] = mode
        if mode == "sender":
            fields["sender"] = "wrong"
        if mode == "denom":
            fields["denom"] = "?"
        if mode == "empty":
            return b"null"
        if mode == "invalid":
            return b"no"
        if mode == "array":
            return b"[]"
        if mode == "object":
            return b"{"
        if mode == "duplicate":
            return (
                b'{"amount":null,"memo":"test","memo":null,'
                + json.dumps(fields).encode()[1:]
                + b" trailing"
            )
        return json.dumps(fields, ensure_ascii=False).encode()

    with patch("signed_forwarding.data", payload):
        run(
            net,
            timeout,
            False,
            direct_ack=b'{"error":"failed"}',
            expected=code,
            on_close=close,
        )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for raw, code in (("-1", 111222), ("0", 0), ("0x4268", 0)):
            check(net, raw, code=code)
        for mode, code in {
            "escaped": 0,
            "duplicate": 0,
            "extra": 4,
            "types": 4,
            "amount": 5,
            "sender": 1,
            "denom": 111222,
            "empty": 5,
            "invalid": 4,
            "array": 4,
            "object": 4,
        }.items():
            for timeout, close in ((False, False), (True, False), (True, True)):
                print(net, mode, timeout, close)
                check(net, mode, timeout, close, code)
