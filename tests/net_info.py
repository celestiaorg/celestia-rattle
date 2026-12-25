"""Exercise live network metadata across three independently authenticated transports."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json

from broadcast_commit import rpc, call
from follow_peer import node
from participants import setup


def network(addr, expected):
    deadline = monotonic() + 10
    while True:
        result = json.loads(rpc(addr, None, "/net_info"))["result"]
        if int(result["n_peers"]) == expected:
            break
        assert monotonic() < deadline, (expected, result)
        sleep(0.05)
    peers = result["peers"]
    assert len(peers) == expected
    assert len({p["node_info"]["id"] for p in peers}) == expected
    for p in peers:
        info = p["node_info"]
        assert len(info["id"]) == 40 and info["moniker"] == "celestia-rattle"
        assert p["remote_ip"] == "127.0.0.1"
        status = p["connection_status"]
        assert int(status["Duration"]) > 0
        assert [row["ID"] for row in status["Channels"]] == list(
            bytes.fromhex(info["channels"])
        )
    return result


def check(path):
    nodes, init, _, tx = setup(path, 2, 2)
    (hub, log), (key, other) = nodes.values()
    with node(
        log,
        init,
        f"--validator={hub}",
        "--sync-port=0",
        "--cat-port=0",
        "--round-port=0",
        "--block-ms=350",
    ) as (producer, origin):
        links = [producer.stderr.readline().strip().decode() for _ in range(3)]
        sync, cat, relay = links
        before = network(origin, 0)
        assert before["listening"]
        assert before["listeners"] == [
            f"Listener(@{link.split('@')[1]})" for link in links
        ]
        with node(
            other, init, f"--validator={key}", f"--round-peer={relay}", "--block-ms=350"
        ) as (_, signer):
            peer = network(signer, 1)["peers"][0]
            assert (
                peer["is_outbound"] and peer["node_info"]["id"] == relay.split("@")[0]
            )
            with node(
                path / "observer", init, f"--follow={sync}", f"--cat-peer={cat}"
            ) as (_, client):
                connected = network(client, 2)
                assert not connected["listening"]
                assert all(p["is_outbound"] for p in connected["peers"])
                assert {p["node_info"]["id"] for p in connected["peers"]} == {
                    s.split("@")[0] for s in (sync, cat)
                }
                deadline = monotonic() + 10
                while (
                    int(
                        json.loads(rpc(client, None, "/abci_info"))["result"][
                            "response"
                        ].get("last_block_height", 0)
                    )
                    < 1
                ):
                    assert monotonic() < deadline
                    sleep(0.1)
                result = json.loads(rpc(client, call(tx)))["result"]
                assert int(result["height"]) > 1
                current = network(origin, 3)
                rows = json.loads(rpc(origin, None, "/dump_consensus_state"))["result"][
                    "peers"
                ]
                assert (
                    len(rows) == 3 and sum(p["peer_state"] is None for p in rows) == 2
                )
                row = next(p for p in rows if p["peer_state"])
                remote = next(
                    p
                    for p in current["peers"]
                    if p["node_info"]["channels"] == "2021223840"
                )
                assert row["node_address"].startswith(remote["node_info"]["id"] + "@")
                state = row["peer_state"]
                assert (
                    int(state["stats"]["votes"]) >= 2
                    and int(state["stats"]["block_parts"]) > 0
                ), state
                assert int(state["round_state"]["height"]) >= int(result["height"])
                assert state["round_state"]["round"] == 0
                deadline = monotonic() + 5
                while state["round_state"]["step"] != 6:
                    assert monotonic() < deadline
                    sleep(0.04)
                    rows = json.loads(rpc(origin, None, "/dump_consensus_state"))[
                        "result"
                    ]["peers"]
                    state = next(p["peer_state"] for p in rows if p["peer_state"])
                assert state["round_state"]["precommits"] in ("_x", "x_")
                for p in current["peers"]:
                    assert not p["is_outbound"]
                    for key in ("SendMonitor", "RecvMonitor"):
                        assert int(p["connection_status"][key]["Bytes"]) > 0
            remaining = network(origin, 1)["peers"][0]
            assert remaining["node_info"]["channels"] == "2021223840"
    print(
        "Verified three listeners, peer identities, directions, traffic counters and disconnects"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
