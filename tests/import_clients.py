"""Restore Tendermint and solo-machine clients and preloaded consensus histories."""

from client_queries import probes, CLIENT
from import_channels import configure as channels, encoded
from import_grants import when
from protocol import msg, fields, num, frame, oracle
from signed_check import execute
import json
from signed_scenario import compare


def configure(g, a, b):
    channels(g, a, b)
    clients = g["ibc"]["client_genesis"]

    def height(n):
        return dict(revision_number="1", revision_height=str(n))

    tm = "/ibc.lightclients.tendermint.v1."
    solo = "/ibc.lightclients.solomachine.v3."

    def any_msg(tag, **data):
        return {"@type": tag, **data}

    spec = dict(
        leaf_spec=dict(
            hash="SHA256",
            prehash_key="NO_HASH",
            prehash_value="SHA256",
            length="VAR_PROTO",
            prefix="AA==",
        ),
        inner_spec=dict(
            child_order=[0, 1],
            child_size=33,
            min_prefix_length=4,
            max_prefix_length=12,
            hash="SHA256",
        ),
    )
    state = any_msg(
        tm + "ClientState",
        chain_id="example-1",
        trust_level=dict(numerator="1", denominator="3"),
        trusting_period="240.005s",
        unbonding_period="480s",
        max_clock_drift="30s",
        frozen_height=dict(revision_height="0", revision_number="0"),
        latest_height=height(2),
        proof_specs=[spec],
        upgrade_path=["upgrade", "upgradedIBCState"],
    )
    key = any_msg("/cosmos.crypto.ed25519.PubKey", key=encoded(bytes(range(32))))
    single = any_msg(
        solo + "ConsensusState",
        public_key=key,
        diversifier="seed",
        timestamp="1234567890000000000",
    )
    solo_state = any_msg(
        solo + "ClientState",
        sequence="9",
        is_frozen=False,
        consensus_state={k: v for k, v in single.items() if k != "@type"},
    )
    tm_id = "07-tendermint-0"
    solo_id = "06-solomachine-1"

    def record(n):
        return dict(
            height=height(n),
            consensus_state=any_msg(
                tm + "ConsensusState",
                timestamp=when(1791955755 - 10 + n),
                root=dict(hash=encoded(bytes([n]) * 32)),
                next_validators_hash=encoded(bytes(range(32))),
            ),
        )

    clients.update(
        next_client_sequence="2",
        clients=[
            dict(client_id=tm_id, client_state=state),
            dict(client_id=solo_id, client_state=solo_state),
        ],
        clients_consensus=[
            dict(client_id=tm_id, consensus_states=[record(1), record(2)]),
            dict(
                client_id=solo_id,
                consensus_states=[dict(height=height(9), consensus_state=single)],
            ),
        ],
    )


def scenario(a, b, keys, tx, legacy):
    methods = list(probes(1, 2))
    methods.extend(
        (CLIENT + name, msg(1, b"06-solomachine-1"))
        for name in (b"ClientState", b"ClientStatus", b"ConsensusStates")
    )
    return (
        [[], []],
        [],
        lambda h: [msg(6, msg(1, data) + msg(2, path)) for path, data in methods],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        rows = compare(net, scenario, configure)
        replies = [
            dict(fields(next(fields(r))[1])).get(7, b"")
            for q, r, _ in rows
            if next(fields(q))[0] == 6
        ]
        assert b"example-1" in replies[0]
        assert b"seed" in replies[-3]
        assert any(bytes([2]) * 32 in value for value in replies)

        init = dict(fields(next(fields(rows[0][0]))[1]))
        for i, value in enumerate(
            [["*", "test"], ["a", "a"], ["a", " "], ["a"], ["*"], ["*"]]
        ):
            g = json.loads(init[5])
            g["ibc"]["client_genesis"]["params"]["allowed_clients"] = value
            timeout = g["ibc"]["channel_genesis"]["params"]["upgrade_timeout"]
            if i == 4:
                timeout["timestamp"] = "0"
            if i == 5:
                timeout["height"]["revision_height"] = "4"
            q = msg(
                5,
                msg(1, init[1])
                + msg(2, init[2])
                + msg(3, init[3])
                + msg(5, json.dumps(g).encode())
                + num(6, init[6]),
            )
            expected = next(fields(oracle(frame(q))[0][1]))
            got = execute([q])[0]
            assert expected[0] == 1 and expected == got, (expected, got)
