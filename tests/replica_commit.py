"""Admit on a replica, gossip to the producer and await the verified commit."""

import json
from itertools import islice
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from broadcast_commit import call, rpc
from follow_peer import node
from participants import setup
from protocol import frames, frame
from round_net import large_blob
from solo import exe


def height(peer):
    info = json.loads(rpc(peer, None, "/abci_info"))["result"]["response"]
    return int(info.get("last_block_height", 0))


def replicate(path, enable):
    nodes, genesis, _, tx = setup(
        path, 1, enable, make_tx=large_blob if enable else None
    )
    home, log = next(iter(nodes.values()))
    replica = path / "replica"
    with node(
        log,
        genesis,
        f"--solo={home}",
        "--block-ms=300",
        "--sync-port=0",
        "--cat-port=0",
    ) as (producer, origin):
        sync, cat = [producer.stderr.readline().strip().decode() for _ in range(2)]
        with node(replica, genesis, f"--follow={sync}", f"--cat-peer={cat}") as (
            _,
            peer,
        ):
            deadline = monotonic() + 12
            while height(peer) < 1:
                assert monotonic() < deadline
                sleep(0.05)
            result = json.loads(rpc(peer, call(tx)))["result"]
            h = int(result["height"])
            assert h > 1 and height(peer) >= h
            for key in ("check_tx", "tx_result"):
                assert result[key].get("code", 0) == 0, result
            for uri in ("/tx?hash=0x" + result["hash"], f"/block_results?height={h}"):
                actual = rpc(peer, None, uri)
                assert "result" in json.loads(actual) and actual == rpc(
                    origin, None, uri
                )
        stop = height(origin) + 1
        deadline = monotonic() + 12
        while height(origin) <= stop:
            assert monotonic() < deadline
            sleep(0.05)
        # The inclusive cap only requires a child at stop + 1.
        check_output(
            [
                exe,
                "observe-http",
                "0",
                replica,
                f"--sync-from={sync}/1000",
                f"--stop-height={stop}",
            ],
            input=frame(genesis),
            timeout=12,
        )
        saved = replica.read_bytes()
        assert len(list(frames(saved))) == stop + 1
        prefix = b"".join(map(frame, islice(frames(log.read_bytes()), stop + 1)))
        assert check_output([exe, "observe-chain"], input=saved) == check_output(
            [exe, "observe-chain"], input=prefix
        )
    check_output(
        [
            exe,
            "observe-http",
            "0",
            replica,
            f"--follow={sync}",
            f"--stop-height={stop}",
        ],
        input=frame(genesis),
        timeout=12,
    )
    assert replica.read_bytes() == saved
    print(
        len(tx), "bytes committed through replica at", h, "and replayed through", stop
    )


if __name__ == "__main__":
    for activation in (0, 2):
        with TemporaryDirectory() as tmp:
            replicate(Path(tmp), activation)
