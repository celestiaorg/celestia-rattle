"""Compare JSON-RPC batch parsing and dispatch with the Rust server."""

from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output
from itertools import product
import json
from rpc import fixture, exe, frames, frame


def cases():
    values = [
        None,
        0,
        1,
        -12,
        10.23,
        1e27,
        True,
        False,
        "",
        "α<&>",
        ["s", True, {}, None],
        {"z": [3], "a": -4},
    ]
    for id_, method in product(values, [*values, "health", "unknown"]):
        req = {"ID": id_, "Method": method}
        for obj in [req, [req], [{"id": 1, "method": "health"}, req], [req, False]]:
            yield json.dumps(obj).encode()
    for val in values:
        yield json.dumps(val).encode()
        yield json.dumps({"id": 3, "jsonrpc": val}).encode()
    for n in range(14):
        yield json.dumps([{"method": "health", "id": i} for i in range(n)]).encode()
    yield b'{"id":1,"id":3,"method":"bad","METHOD":"health"}'
    yield b'  [{"id":1,"method":"health"},{}] '
    yield b"{bad json"
    yield b"xxx"
    yield rb'{"ignored":"\x"}'
    yield rb'{"other":"\u010x"}'
    yield rb'[{"method":"health","id":1},{"ignored":"\q"}]'


def compare(path):
    stream = b"".join(map(frame, cases()))
    expected = frames(check_output(["target/rpc_oracle", "--requests"], input=stream))
    got = frames(check_output([exe, "rpc", path], input=stream))
    errors = []
    for req, a, b in zip(cases(), expected, got, strict=True):
        if a != b:
            errors.append((req[:65], a[-143:], b[-143:]))
    print(len(list(cases())), "Rust request vectors", len(errors), "differences")
    assert not errors, errors[:2]


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        init, data = fixture("staking")
        it = frames(data)
        path = Path(tmp) / "journal"
        path.write_bytes(
            list(
                frames(
                    check_output(
                        [exe, "import-blocks"],
                        input=init + frame(next(it)) + frame(next(it)),
                    )
                )
            )[2]
        )
        compare(path)
