"""Forwarded packet refund and recovery destinations, traces and capabilities."""

import json

from signed_forwarding import data, encoded, run


def check(net, mode, code=0, timeout=True):
    def configure(g, record, a, b):
        if mode in ("fallback", "both", "long"):
            record["original_sender_address"] = (
                "x"
                if mode != "long"
                else "a" * 90 + "1qypqxpq9qcrsszg2pvxq6rs0zqg3yyc53m8tvl"
            )
            if mode == "both":
                record["packet_data"] = encoded(b"[]")
        if mode == "missing":
            record["refund_channel_id"] = "channel-9"
        if mode == "receiver":
            record["packet_data"] = encoded(
                data(a, b).replace(b"celestia", rb"ce\u006cestia")
            )
        if mode == "valid":
            g["transfer"]["denom_traces"] = [
                {"path": "transfer/channel-0", "base_denom": "utia"}
            ]

    def payload(a, b, n):
        obj = json.loads(data(a, b, n))
        if mode.startswith("ibc/"):
            obj["denom"] = mode
        if mode == "mint":
            obj["denom"] = "transfer/channel-0/utia"
        if mode == "valid":
            from hashlib import sha256

            obj["denom"] = (
                "ibc/" + sha256(b"transfer/channel-0/utia").hexdigest().upper()
            )
        return json.dumps(obj, separators=(",", ":")).encode()

    recovery = mode in ("fallback", "both", "long", "receiver", "mint")
    run(
        net,
        timeout,
        recovery,
        fallback=recovery,
        expected=code,
        payload=payload,
        customize=configure,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode, code in [
            ("fallback", 1),
            ("both", 1),
            ("long", 0),
            ("receiver", 0),
            ("missing", 7),
            ("ibc/00", 3),
            ("ibc/xyz", 3),
            ("ibc/zz", 3),
            ("ibc/" + "AA" * 32, 6),
            ("valid", 0),
            ("mint", 0),
        ]:
            for timeout in (False, True):
                print(net, mode, timeout)
                check(net, mode, code, timeout)
