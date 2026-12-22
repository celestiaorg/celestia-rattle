"""Compare generated REST bindings to celestia-rs on real signed chains."""

from pathlib import Path
import re
from tempfile import TemporaryDirectory
from subprocess import check_output
from protocol import fields, frame, frames, msg
from rpc import exe, fixture


def request(uri, method="GET", body=b"", height=None):
    return (
        msg(1, method.encode())
        + msg(2, uri.encode())
        + (msg(3, str(height).encode()) if height is not None else b"")
        + msg(4, body)
    )


def cases():
    for method, pattern in re.findall(
        r'^\("(GET|POST)","(.*?)",', Path("src/rest_schema.rt").read_text(), re.M
    ):
        for v in ["1", "abc"] if "{" in pattern else ["1"]:
            uri = re.sub(r"\{[^}]+\}", v, pattern)
            yield uri, request(uri, method)
            if method == "GET":
                extra = "?pagination.limit=1&pagination.count_total=true&unknown=x"
                yield uri + extra, request(uri + extra)
    for height in ("", 0, "-1", "invalid", "99999"):
        yield (
            "height " + str(height),
            request("/cosmos/bank/v1beta1/supply", height=height),
        )
    for suffix in (
        "?pagination.limit=x",
        "?pagination.reverse=0",
        "?pagination.key=YQ",
        "?pagination.key=YQ%3D%3D",
        "?pagination.offset=-1",
        "?pagination.key=8+0=",
    ):
        yield suffix, request("/cosmos/bank/v1beta1/balances/a" + suffix)
    for uri in (
        "/",
        "/nope",
        "/cosmos/gov/v1/proposals?proposal_status=abc",
        "/ibc/apps/transfer/v1/denom_hashes/transfer/channel-0/utia",
        "/cosmos/gov/v1/proposals/18446744073709551616",
    ):
        yield uri, request(uri)


def prepare(path, net):
    _, _, j = frames(check_output([exe, "import-blocks"], input=b"".join(fixture(net))))
    path.write_bytes(j)
    history = []
    for record in frames(j.split(b"\n", 1)[1]):
        req = next(frames(record))
        history.append(req)
        if next(fields(req))[0] == 20:
            history.append(msg(11))
    return b"".join(frame(msg(5, r)) for r in history)


def compare(net, path):
    history = prepare(path, net)
    names, queries = zip(*cases())
    data = b"".join(map(frame, queries))
    want = frames(check_output(["target/rest_oracle"], input=history + data))
    actual = frames(check_output([exe, "rest", path], input=data))
    count = 0
    for name, a, w in zip(names, actual, want, strict=True):
        a, w = dict(fields(a)), dict(fields(w))
        if a[1] != w[1] or a[2] != w[2]:
            i = next(
                (i for i, (x, y) in enumerate(zip(a[2], w[2])) if x != y),
                min(len(a[2]), len(w[2])),
            )
            print(
                name,
                a[1],
                w[1],
                a[2][max(0, i - 12) : i + 64],
                w[2][max(0, i - 12) : i + 64],
            )
            count += 1
    print(net, len(names), "REST replies", count, "mismatches")
    assert not count


if __name__ == "__main__":
    import sys

    with TemporaryDirectory() as d:
        for net in sys.argv[1:] or ["staking", "blob", "ibc"]:
            compare(net, Path(d) / net)
