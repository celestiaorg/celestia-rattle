"""Gateway JSON requests on every POST binding, including transaction codecs."""

from base64 import b64encode
from pathlib import Path
import re
import json
from subprocess import check_output
from tempfile import TemporaryDirectory
from protocol import fields, frame, frames
from rest import prepare, request, exe


def cases():
    for path in re.findall(
        r'^\("POST","(.*?)",', Path("src/rest_schema.rt").read_text(), re.M
    ):
        for body in [
            b"",
            b"{}",
            b" ",
            b"[]",
            b"true",
            b"null",
            b"{",
            b'{"x":}',
            b'{"x":1}',
            b'{"x":1,}',
            b'{"x":1} {}',
        ]:
            yield path, body
    for name, field in (
        ("decode", "tx_bytes"),
        ("simulate", "tx_bytes"),
        ("decode/amino", "amino_binary"),
        ("txs", "tx_bytes"),
        ("encode", "tx"),
    ):
        for value in (
            None,
            False,
            0,
            1,
            [],
            "",
            "YQ==",
            "YQ",
            "ab??",
            "YQ=",
            "AA==",
            "-w==",
            {},
            {"body": {}},
            {"unknown": 1},
        ):
            yield "/cosmos/tx/v1beta1/" + name, json.dumps({field: value}).encode()
    for mode in ["x", 1, 2, 3, 4, "BROADCAST_MODE_SYNC", "BROADCAST_MODE_ASYNC"]:
        yield (
            "/cosmos/tx/v1beta1/txs",
            json.dumps({"tx_bytes": "YQ==", "mode": mode}).encode(),
        )
    for count in [0, 1, 20, 21]:
        yield (
            "/celestia/core/v1/tx/batch",
            json.dumps({"tx_ids": ["ab"] * count}).encode(),
        )
    for msg in [
        {
            "@type": "/cosmos.bank.v1beta1.MsgSend",
            "from_address": "a",
            "to_address": "b",
            "amount": [{"denom": "utia", "amount": "99"}],
        },
        {"@type": "/unknown"},
        {},
    ]:
        tx = {
            "body": {"messages": [msg], "memo": "hi", "timeout_height": "1"},
            "auth_info": {},
            "signatures": ["AA=="],
        }
        yield "/cosmos/tx/v1beta1/encode", json.dumps({"tx": tx}).encode()


def compare(path, net):
    init = prepare(path, net)
    requests = list(cases())
    for row in frames(init):
        tag, b = next(fields(dict(fields(row))[5]))
        if tag == 20:
            for k, tx in fields(b):
                if k == 1:
                    for method in ("decode", "simulate"):
                        requests.append(
                            (
                                "/cosmos/tx/v1beta1/" + method,
                                json.dumps(
                                    {"tx_bytes": b64encode(tx).decode()}
                                ).encode(),
                            )
                        )
    wire = b"".join(frame(request(uri, "POST", body)) for uri, body in requests)
    expected = frames(check_output(["target/rest_oracle"], input=init + wire))
    actual = frames(check_output([exe, "rest", path], input=wire))
    count = 0
    for (name, body), a, w in zip(requests, actual, expected, strict=True):
        a, w = dict(fields(a)), dict(fields(w))
        if a[1] != w[1] or a[2] != w[2]:
            i = next(
                (i for i, (x, y) in enumerate(zip(a[2], w[2])) if x != y),
                min(len(a[2]), len(w[2])),
            )
            print(
                name,
                body[:35],
                a[1],
                w[1],
                a[2][max(0, i - 5) : i + 85],
                w[2][max(0, i - 5) : i + 85],
            )
            count += 1
    print(net, len(requests), count)
    assert count == 0


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        for net in ("staking", "ibc", "blob"):
            compare(Path(d) / net, net)
