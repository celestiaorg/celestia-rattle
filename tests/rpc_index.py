"""RPC endpoint links reflect the loaded stores, with upstream argument names."""

from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory

from protocol import frame, frames
from rpc import exe, fixture, root
from status_rpc import public_config


def check(cmd, routes):
    with Popen(cmd, stdout=PIPE) as proc:
        try:
            host, port = proc.stdout.readline().decode().strip().split(":")
            start = "<html><body><br>Available endpoints:<br><br>Endpoints that require arguments:<br>"
            for key, args in sorted(routes.items()):
                link = f"//{host}:{port}/{key}?" + "&".join(a + "=_" for a in args)
                start += f'<a href="{link}">{link}</a></br>'
            want = (start + "</body></html>").encode()
            for verb, path in [("GET", "/"), ("POST", "/"), ("GET", "/?x=1")]:
                with closing(HTTPConnection(host, int(port), timeout=5)) as conn:
                    conn.request(verb, path, headers={"Host": "localhost"})
                    result = conn.getresponse()
                    assert (result.status, result.getheader("Content-Type")) == (
                        200,
                        "text/html",
                    )
                    got = result.read()
                    assert got == want, set(got.split(b"</br>")) ^ set(
                        want.split(b"</br>")
                    )
        finally:
            proc.terminate()


def run(tmp):
    lines = check_output(["target/rpc_oracle", "--routes"], text=True).splitlines()
    routes = {k.split()[0]: k.split()[1:] for k in lines}
    for k in [
        "subscribe",
        "unsubscribe",
        "unsubscribe_all",
        "broadcast_tx_commit",
        "broadcast_evidence",
    ]:
        routes.pop(k)
    init, data = fixture("staking")
    it = frames(data)
    blocks, state, journal = frames(
        check_output(
            [exe, "import-blocks"], input=init + frame(next(it)) + frame(next(it))
        )
    )
    files = [tmp / k for k in ("journal", "blocks", "state", "genesis", "config")]
    for path, raw in zip(
        files,
        [
            journal,
            blocks,
            state,
            (root.parent / "rpccorpus/staking/genesis.json").read_bytes(),
            public_config("staking"),
        ],
        strict=True,
    ):
        path.write_bytes(raw)
    check([exe, "rpc-pool-http", files[0], "0", *files[1:]], routes)
    for key in [
        "check_tx",
        "broadcast_tx_sync",
        "broadcast_tx_async",
        "num_unconfirmed_txs",
        "unconfirmed_txs",
    ]:
        routes.pop(key)
    check([exe, "rpc-http", files[0], "0", *files[1:]], routes)
    check(
        [exe, "rpc-http", files[0], "0"],
        {k: routes[k] for k in ["abci_info", "abci_query", "health", "net_info"]},
    )
    print("Matched Rust route argument names in nine HTTP indexes")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
