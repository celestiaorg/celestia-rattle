"""Check object normalization, raw compaction and JSON errors in PFM next."""

import json
from signed_forwarding import data
from receive_tokens import run


def variants(a, b):
    cases = [
        '{"z":1, "a":2, "z":3, "b":[2.00, 1.1e22, 0.00000001]}',
        '{"x":5.0,"k":{"word":"<&>","line":"\u2028","alt":-0.0}}',
        r'{"\u0078":1,"b":0,"x":2,"a\n":"\u005c","😄":true}',
        '{"array":[{"a":1,"b":0,"a":4},null,false,true]}',
        '[1.50,2e+3,"<&>", {"x":2,"x":4}]',
        "1.50",
        "false",
        "null",
    ]
    cases.extend(
        json.dumps(x)
        for x in [
            '{"x":1.50, "x":2e+0, "y":"<hi>&"}',
            "[]",
            '"abc"',
            '  {"a": [1, 2]} \n',
            "true",
            "null",
            "0",
            "-1e11",
            '[1.5e+7, -0, {"y": "a  b"}]',
            "1e400",
            "",
            "   ",
            "abc",
            "no",
            "faux",
            "tr",
            "[",
            "[1,]",
            "[1 2]",
            '{"a":}',
            "{x:1}",
            '{"a" 1}',
            '{"a":1 "k":2}',
            '{"a":2',
            "01",
            "1..",
            "1e-",
            "1ex",
            "-+2",
            "true false",
            '"unclosed',
            '"bad\\v"',
            '"bad\\u1zz1"',
            '"bad\n"',
            r'"\u00f6"',
            '{"x":"\u2028"}',
        ]
    )
    out = []
    for raw in cases:
        header = json.dumps(
            dict(port="transfer", channel="channel-0", receiver=b.decode())
        )
        memo = '{"forward":' + header[:-1] + ',"next":' + raw + "}}"
        out.append(json.dumps(dict(json.loads(data(a, b)), memo=memo)).encode())
    return out


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, variants=variants)
