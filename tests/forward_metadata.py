"""Compare Go map selection and struct decoding in packet-forward memos."""

import json
from receive_tokens import run
from signed_forwarding import data


def variants(a, b):
    target = b.decode()
    fields = dict(receiver=target, channel="channel-0", port="transfer")

    def encode(**kw):
        return json.dumps(dict(forward=dict(fields, **kw)), ensure_ascii=False)

    base = encode()
    inner = json.dumps(fields)
    memos = [
        encode(other=123),
        encode(**{"❓": "foo"}),
        encode(receiver="非 ASCII"),
        encode(receiver="a\nb"),
        base.replace("forward", "Forward"),
        base.replace("receiver", "RECEIVER"),
        base.replace("channel", "cHaNnEl"),
        base.replace("receiver", r"receiv\u0065r"),
        base.replace("forward", r"forw\u0061rd"),
        base.replace("transfer", r"tran\u0073fer"),
        encode(port="other"),
        encode(channel="channel-89"),
        '{"forward":null,"forward":' + inner + "}",
        '{"forward":' + inner + ',"forward":null}',
        '{"forward":' + inner + ',"FORWARD":{"receiver":null}}',
        '{"forward":{"port":"transfer"},"Forward":{"receiver":"'
        + target
        + '","channel":"channel-0"}}',
        '{"forward":' + inner + ',"forward":{"receiver":"another"}}',
        '{"forward":' + inner + ',"forward":{"receiver":3,"timeout":"2bad"}}',
        '{"forward":' + inner + ',"nested":[{"other":1e500}]}',
        '{"forward":' + inner + ',"Forward":{"retries":3,"retries":null}}',
        encode(receiver=1),
        encode(channel=12),
        encode(port=False),
        encode(retries=2.0),
        encode(retries=-1),
        encode(retries="4"),
        encode(timeout="missing", channel=42),
        encode(receiver=None),
        encode(receiver=""),
        encode(port=""),
        encode(channel="c/1"),
        encode(port="❌"),
        encode(channel="bad id!!"),
        encode(next={"msg": 1}),
        encode(next='{"memo":true}'),
    ]
    return [
        json.dumps(dict(json.loads(data(a, b)), memo=memo)).encode() for memo in memos
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, variants=variants)
