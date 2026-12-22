"""Drive a timed single-validator chain entirely over loopback RPC."""

from hashlib import sha256
import json
from pathlib import Path
from subprocess import DEVNULL, PIPE, Popen, check_output
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from apply_chain import address, ec, exe, genesis, sign
from broadcast_commit import rpc, call
from protocol import fields, frames


def live(path):
    chain = b"rattle-solo"
    home = path / "validator"
    pub = check_output([exe, "validator-init", home, chain])
    addr = sha256(pub).digest()[:20]
    sender = ec.generate_private_key(ec.SECP256K1())
    a = address(sender)
    init, _, _ = genesis(pub, a, addr)
    state = json.loads(dict(fields(next(fields(init))[1]))[5])
    document = path / "genesis.json"
    document.write_text(
        json.dumps(
            dict(
                chain_id=chain.decode(),
                genesis_time="2026-01-01T00:00:00Z",
                consensus_params=dict(version=dict(app="10")),
                app_state=state,
            )
        )
    )
    log = path / "log"
    cmd = [
        exe,
        "observe-http",
        "0",
        log,
        f"--solo={home}",
        f"--genesis={document}",
        "--block-ms=250",
        "--rest-port=0",
    ]
    last = 0
    for seq in range(2):
        with Popen(cmd, stdin=DEVNULL, stdout=PIPE, stderr=PIPE) as proc:
            try:
                line = proc.stderr.readline().decode().strip()
                assert ":" in line, line
                host, port = line.split(":")
                peer = (host, int(port))
                rest = proc.stderr.readline().decode().strip()

                def balance():
                    raw = rpc(
                        (rest,),
                        None,
                        "/cosmos/bank/v1beta1/balances/"
                        + a.decode()
                        + "/by_denom?denom=utia",
                    )
                    return int(json.loads(raw)["balance"]["amount"])

                deadline = monotonic() + 8
                while True:
                    raw = rpc(peer, None, "/status")
                    status = json.loads(raw)["result"]
                    h = int(status["sync_info"]["latest_block_height"])
                    assert status["validator_info"]["voting_power"] == "2"
                    if h > last:
                        break
                    assert monotonic() < deadline, status
                    sleep(0.05)
                assert status["validator_info"]["address"] == addr.hex().upper()
                assert status["validator_info"]["voting_power"] == "2"
                amount = balance()
                tx = sign(sender, a, seq=seq, account=2, chain=chain, fee_amount=1200)
                result = json.loads(rpc(peer, call(tx)))["result"]
                assert int(result["height"]) > h, result
                for key in ("check_tx", "tx_result"):
                    assert result[key].get("code", 0) == 0
                last = int(result["height"])
                found = json.loads(rpc(peer, None, "/tx?hash=0x" + result["hash"]))[
                    "result"
                ]
                assert int(found["height"]) == last
                assert balance() == amount - 1237
            finally:
                proc.terminate()
                proc.wait()
                if proc.returncode == 2:
                    print(proc.stderr.read()[:250])
    replay = check_output([exe, "observe-chain"], input=log.read_bytes())
    assert len(list(frames(replay))) >= 1 + 3 * last
    print(
        last,
        "timed heights, two committed HTTP broadcasts and genesis restart verified",
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        live(Path(tmp))
