"""Run a throwaway single-validator celestia-appd on loopback for interop tests.

Set CELESTIA_APPD to the Go binary. Every port is chosen freely and the process
is stopped at the end of the context.
"""

from contextlib import contextmanager, suppress
from os import environ
from pathlib import Path
from random import randrange
from shutil import copy
from time import monotonic, sleep
from urllib.request import urlopen
import json, re, socket, subprocess

APPD = environ.get("CELESTIA_APPD", "celestia-appd")
CHAIN = "interop-1"


def ports(n):
    """Free ports below the ones that the kernel gives to outgoing connections.
    A node that dials could otherwise take a port before its owner listens."""
    held = {}
    while len(held) < n:
        port = randrange(12000, 32000)
        if port not in held:
            with suppress(OSError):
                held[port] = socket.create_server(("127.0.0.1", port))
    for s in held.values():
        s.close()
    return list(held)


def run(home, *args):
    result = subprocess.run(
        [APPD, *args, "--home", str(home)], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr[-2000:]
    return result.stdout.strip()


def create(home, chain=CHAIN):
    keyring = "--keyring-backend=test"
    run(home, "init", chain, "--chain-id", chain)
    run(home, "keys", "add", "validator", keyring)
    owner = run(home, "keys", "show", "validator", "-a", keyring)
    run(home, "genesis", "add-genesis-account", owner, "1000000000000000utia")
    run(
        home, "genesis", "gentx", "validator", "5000000000utia", "--fees=500utia",
        keyring, "--chain-id", chain, "--commission-rate=0.2",
        "--commission-max-rate=1.0", "--commission-max-change-rate=1.0",
    )
    run(home, "genesis", "collect-gentxs")


def configure(path, section, **values):
    """Change keys of one section, "" being the start of the file."""
    text = path.read_text()
    start = text.index(f"\n[{section}]\n") if section else 0
    for key, value in values.items():
        value = json.dumps(value)
        pattern = re.compile(rf"(?m)^{key.replace('_', '[-_]')} *=.*$")
        match = pattern.search(text, start)
        assert match, (section, key)
        name = match[0].split("=")[0]
        text = text[: match.start()] + f"{name}= {value}" + text[match.end() :]
    path.write_text(text)


class Node:
    def __init__(self, home, p2p, rpc):
        self.home, self.rpc_port = home, rpc
        self.id = run(home, "comet", "show-node-id")
        self.address = f"{self.id}@127.0.0.1:{p2p}"
        self.log = home / "node.log"

    def rpc(self, path):
        with urlopen(f"http://127.0.0.1:{self.rpc_port}/{path}", timeout=10) as r:
            return json.load(r)["result"]

    def height(self):
        return int(self.rpc("status")["sync_info"]["latest_block_height"])

    def peers(self):
        return self.rpc("net_info")["peers"]


def wait(what, test, seconds=60):
    end = monotonic() + seconds
    while True:
        try:
            if result := test():
                return result
        except OSError:
            pass
        assert monotonic() < end, f"timed out: {what}"
        sleep(0.2)


@contextmanager
def go_node(home, p2p_options=None, app_options=None, env=None, height=1, args=(),
            genesis=None, sync_options=None):
    """Run a new validator, or a full node of the chain with the given genesis."""
    home = Path(home)
    if not (home / "config/genesis.json").exists():
        if genesis:
            run(home, "init", "follower", "--chain-id", CHAIN)
            copy(genesis, home / "config/genesis.json")
        else:
            create(home)
    p2p, rpc, grpc, signer = ports(4)
    config, app = home / "config/config.toml", home / "config/app.toml"
    options = dict(
        laddr=f"tcp://127.0.0.1:{p2p}", addr_book_strict=False, allow_duplicate_ip=True
    )
    configure(config, "", priv_validator_grpc_laddr=f"127.0.0.1:{signer}")
    configure(config, "p2p", **{**options, **(p2p_options or {})})
    configure(config, "statesync", **(sync_options or {}))
    configure(config, "rpc", laddr=f"tcp://127.0.0.1:{rpc}", pprof_laddr="",
              grpc_laddr="")
    configure(app, "grpc", address=f"127.0.0.1:{grpc}")
    for section, values in (app_options or {}).items():
        configure(app, section, **values)
    node = Node(home, p2p, rpc)
    with node.log.open("ab") as log:
        proc = subprocess.Popen(
            [APPD, "start", "--home", str(home), "--force-no-bbr", *args],
            stdout=log, stderr=log, env={**environ, **(env or {})},
        )
        node.proc = proc
        try:
            def ready():
                assert proc.poll() is None, node.log.read_text()[-3000:]
                return node.height() >= height

            wait("Go node", ready)
            yield node
        finally:
            proc.terminate()
            try:
                proc.wait(20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
