"""Compare voted IBC client recovery, rollback and failure reasons with celestia-rs."""

from copy import deepcopy
from hashlib import sha256

from delegate_gas import delegate
from gov_escrow import proposals
from import_channels import encoded
from import_clients import CLIENT
from import_clients import configure as clients
from import_grants import when
from protocol import fields, msg
from signed_check import bech32
from signed_scenario import compare


def run(net, mode):
    start = 1791955755 if net == "empty" else 1792048738
    gov = bech32(sha256(b"gov").digest()[:20]).decode()
    solo = mode in ("solo", "same_key", "short", "solo_other")
    other = mode in ("other", "solo_other")
    subject = "06-solomachine-1" if solo else "07-tendermint-0"
    sub = "06-solomachine-2" if solo != other else "07-tendermint-2"
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        clients(g, a, b)
        genesis = g["ibc"]["client_genesis"]
        genesis["next_client_sequence"] = "3"
        idx = int(solo)
        source = genesis["clients"][idx]["client_state"]
        new = deepcopy(source)
        if idx:
            source["is_frozen"] = True
            if mode != "short":
                new["sequence"] = "12"
            if mode != "same_key":
                new["consensus_state"]["public_key"]["key"] = encoded(
                    bytes(range(32, 64))
                )
        else:
            if mode != "expired":
                source["frozen_height"]["revision_height"] = "1"
            else:
                source["trusting_period"] = "1s"
            source["allow_update_after_expiry"] = True
            new["chain_id"] = "substitute-1"
            new["trusting_period"] = "360s"
            new["latest_height"]["revision_height"] = "5"
            if mode == "mismatch":
                new["max_clock_drift"] = "29s"
            if mode == "inactive":
                new["frozen_height"]["revision_height"] = "2"
            record = deepcopy(genesis["clients_consensus"][0]["consensus_states"][1])
            record["height"]["revision_height"] = "5"
            record["consensus_state"]["timestamp"] = when(start)
            genesis["clients_consensus"].append(
                {"client_id": sub, "consensus_states": [record]}
            )
            metadata = []
            for name, v in (
                ("processedHeight", b"1-3"),
                ("processedTime", (start * 10**9).to_bytes(8)),
            ):
                if mode == name:
                    continue
                metadata.append(
                    {
                        "key": encoded(("consensusStates/1-5/" + name).encode()),
                        "value": encoded(v),
                    }
                )
            genesis["clients_metadata"].append(
                {"client_id": sub, "client_metadata": metadata}
            )
        if other:
            # The substitute has the other type, and a larger height.
            new = deepcopy(genesis["clients"][1 - idx]["client_state"])
            tendermint = genesis["clients"][0]["client_state"]
            if mode == "other":
                tendermint["chain_id"] = "example"
                tendermint["latest_height"] = {"revision_height": "5"}
        genesis["clients"].append({"client_id": sub, "client_state": new})

        def recover(x, y):
            return {
                "@type": "/ibc.core.client.v1.MsgRecoverClient",
                "signer": gov,
                "subject_client_id": x,
                "substitute_client_id": y,
            }

        missing = "07-tendermint-77"
        action = recover(subject, sub)
        proposals(
            g,
            a,
            gov.encode(),
            start,
            [
                [recover(missing, sub)],
                [recover(subject, missing)],
                [recover(sub, subject)],
                [action, recover(missing, sub)],
                [action],
                [action],
            ],
            "recovery",
        )

    def scenario(a, b, keys, tx, legacy):
        probes = [msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals"))]
        for name in (subject, sub):
            for method in (b"ClientState", b"ClientStatus", b"ConsensusStates"):
                probes.append(
                    msg(6, msg(1, msg(1, name.encode())) + msg(2, CLIENT + method))
                )
        return (
            [[tx(0, 0, delegate(a, validator, 200000))]] + [[] for _ in range(10)],
            [0],
            lambda h: probes,
        )

    records = compare(net, scenario, configure, reference=False)
    if records is None:
        return
    passed = [
        b"proposal_passed" in e
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, e in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in e
    ]
    assert passed == [
        False,
        False,
        False,
        False,
        mode in ("frozen", "expired", "solo"),
        False,
    ], passed


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for case in (
            "frozen",
            "expired",
            "mismatch",
            "inactive",
            "processedTime",
            "processedHeight",
            "solo",
            "same_key",
            "short",
            "other",
            "solo_other",
        ):
            run(net, case)
