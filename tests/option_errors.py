"""Refuse options that are wrong, given twice, or do not fit together.

Each refusal exits with status 2 before the program reads or opens anything.
"""

from subprocess import run

from commit_vectors import exe

NODE = ["observe-http", "0"]
STREAM = ["observe-stream", "target/none"]
VALIDATOR = "--validator=home"
ONCE = {
    "--p2p-home": "expected one peer network directory",
    "--follow": "expected one follow peer",
    "--sync-from": "expected one sync peer and target",
    "--checkpoint": "missing or duplicate observer checkpoint option",
    "--checkpoint-rpc": "missing or duplicate observer checkpoint option",
    "--snapshot-from": "missing or duplicate observer checkpoint option",
    "--genesis": "expected one genesis file",
    "--public-config": "expected one public config file",
    "--round-mesh": "expected one mesh roster",
    "--round-peer": "expected one round peer",
    "--cat-peer": "expected one CAT peer",
    "--validator": "expected one local validator directory",
    "--solo": "expected one local validator directory",
}
# Options with a number: a bad number, a number out of range, or twice.
NUMBERS = {
    "--stop-height": ("invalid stop height", "expected one positive stop height"),
    "--round-start-ms": (
        "invalid round interval",
        "expected one positive interval per round option",
    ),
    "--round-timeout-ms": (
        "invalid round interval",
        "expected one positive interval per round option",
    ),
    "--round-reconnect-ms": (
        "invalid round interval",
        "expected one positive interval per round option",
    ),
    "--block-ms": ("invalid block interval", "expected one positive block interval"),
    "--round-size": ("invalid round size", "expected one group size of at least two"),
}
PORTS = {
    "--round-port": ("invalid round port", "duplicate round port"),
    "--cat-port": ("invalid CAT port", "duplicate CAT port"),
    "--snapshot-port": ("invalid snapshot port", "duplicate snapshot port"),
    "--sync-port": ("invalid sync port", "duplicate sync port"),
    "--rest-port": ("invalid REST port", "duplicate REST port"),
    "--grpc-port": ("invalid gRPC port", "duplicate gRPC port"),
}
TOGETHER = [
    (["--checkpoint-rpc=x"], "snapshot source options require --checkpoint"),
    (["--snapshot-from=x"], "snapshot source options require --checkpoint"),
    (["--consensus-wal=on"], "consensus WAL requires local validator"),
    (["--consensus-wal=off"], "expected --consensus-wal=on once"),
    (["--round-mesh=x"], "mesh needs --home and a fixed --round-port"),
    (
        ["--round-mesh=x", "--home=x", "--round-port=0"],
        "mesh needs --home and a fixed --round-port",
    ),
    (
        ["--round-mesh=x", "--home=x", "--round-port=9", "--round-size=3"],
        "mesh uses its roster for group size",
    ),
    (["--round-reconnect-ms=5"], "round reconnect requires round networking"),
    (["--round-start-ms=5"], "round discovery requires --round-port"),
    (["--round-timeout-ms=5"], "round timeout requires round networking"),
    (["--round-size=5"], "round size requires round networking"),
    (["--round-port=5"], "choose one round endpoint with --validator"),
    (
        [VALIDATOR, "--round-port=5", "--round-peer=x"],
        "choose one round endpoint with --validator",
    ),
    (["--seeds=x"], "peer network options require --p2p-home"),
    (
        ["--p2p-home=x", "--follow=y"],
        "--p2p-home replaces --follow and --sync-from and cannot sign yet",
    ),
    (
        ["--follow=x", "--sync-from=y"],
        "follow cannot be combined with local signing or --sync-from",
    ),
    (["--home=x"], "observer snapshots require --snapshot-port"),
    (["--snapshot-keep-recent=2"], "observer snapshots require --snapshot-port"),
    (
        ["--snapshot-port=0", "--snapshot-keep-recent=2"],
        "snapshot retention requires --snapshot-interval",
    ),
    (["--snapshot-interval=x"], "invalid node option"),
    (["--snapshot-keep-recent=x"], "invalid snapshot retention"),
    (["--state=x"], "unsupported RPC node option"),
    (["--home"], "expected --option=value"),
]
OTHERS = [
    (["abci-signed", "--record="], "expected one recording path for signed ABCI"),
    (
        ["abci-signed", "--record=x", "--record=y"],
        "expected one recording path for signed ABCI",
    ),
    (["abci-signed", "--state="], "unknown ABCI node option"),
    (["abci-signed", "--other=x"], "unknown ABCI node option"),
    (
        ["abci-signed", "--snapshot-interval=5"],
        "use snapshot options with a snapshot server",
    ),
    (["rpc", "x", "--snapshot-chain="], "expected one snapshot chain ID"),
    (
        ["rpc", "x", "--snapshot-chain=a", "--snapshot-chain=a"],
        "expected one snapshot chain ID",
    ),
]


def cases():
    for name, why in ONCE.items():
        yield [*NODE, name + "="], why
        yield [*NODE, name + "=x", name + "=y"], why
    for name, (bad, why) in NUMBERS.items():
        yield [*NODE, name + "=x"], bad
        yield [*NODE, name + "=0"], why
        yield [*NODE, name + "=5", name + "=5"], why
    for name, (bad, why) in PORTS.items():
        yield [*NODE, name + "=70000"], bad
        yield [*NODE, name + "=5", name + "=5"], why
    for flags, why in TOGETHER:
        yield [*NODE, *flags], why
    yield [*STREAM, "--genesis="], ONCE["--genesis"]
    yield [*STREAM, "--round-port=5"], "unsupported RPC node option"
    yield from OTHERS


if __name__ == "__main__":
    failures = []
    count = 0
    for args, why in cases():
        done = run([exe, *args], input=b"", capture_output=True, timeout=20)
        count += 1
        got = done.stderr.decode().strip()
        if done.returncode != 2 or got != why or done.stdout:
            failures.append((args, done.returncode, got[:120], why))
    assert not failures, "\n".join(map(str, failures))
    print(count, "refused option lists")
