"""Compare packet forwarding callbacks after the outgoing transfer times out."""

import json
from signed_forwarding import data, run


def check(net, mode, expected=0, close=False, recover=False):
    def packet(a, b, amount):
        obj = json.loads(data(a, b, amount))
        if mode in ("amount", "large", "negative", "hex"):
            obj["amount"] = {
                "amount": "bad",
                "large": "90000",
                "negative": "-2",
                "hex": "0x4268",
            }[mode]
        elif mode == "denom":
            obj["denom"] = "?"
        else:
            obj["memo"] = mode
        return json.dumps(obj, separators=(",", ":")).encode()

    retry = mode not in ("amount", "large", "negative", "denom")
    return run(
        net,
        True,
        recover,
        retries=2 if retry else 0,
        expected=expected,
        on_close=close,
        payload=packet,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode, code in [
            ('{"b":1.0, "a":"hi"}', 0),
            ('   {"b": 1.0}  ', 0),
            ("42", 0),
            ("null", 16),
            ('"test"', 16),
            ('"{}"', 0),
            ("no", 1),
            ("{", 1),
            ("{}x", 1),
            ("amount", 1),
            ("large", 1),
            ("negative", 111222),
            ("denom", 111222),
            ("hex", 0),
        ]:
            for recover in [False, True] if mode in ("amount", "large") else [False]:
                for close in (False, True) if code and code != 111222 else (False,):
                    print(net, mode, close, recover)
                    check(net, mode, code, close, recover)
