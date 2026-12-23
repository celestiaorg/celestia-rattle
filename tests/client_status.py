"""Match client status precedence on signed IBC updates and upgrades."""

from hashlib import sha256
from delegate_gas import delegate
from signed_check import bech32
from gov_escrow import proposals
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg
from signed_client_upgrade import fixture, ID
from signed_misbehaviour import evidence_for
from signed_scenario import compare
from simulate_devnets import queries


def run(net, mode):
    setup, messages, _ = fixture(net)
    solo = b"06-solomachine-1"
    local = b"09-localhost"

    validator = None

    def configure(g, a, b):
        nonlocal validator
        setup(g, a, b)
        data = g["ibc"]["client_genesis"]
        data["params"]["allowed_clients"] = ["*"]
        if mode == "denied":
            validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
                "validator_address"
            ].encode()
            gov = bech32(sha256(b"gov").digest()[:20])
            update = {
                "@type": "/ibc.core.client.v1.MsgUpdateParams",
                "signer": gov.decode(),
                "params": {"allowed_clients": ["other"]},
            }
            start = 1792048738 if net == "v9-empty" else 1791955755
            proposals(g, a, gov, start, [[update]], "client allowlist")
        if mode in ("denied", "frozen"):
            data["clients"][0]["client_state"]["frozen_height"]["revision_height"] = "1"
            data["clients"][1]["client_state"]["is_frozen"] = True
        if mode == "missing":
            data["clients_consensus"][0]["consensus_states"].pop()

    def scenario(a, b, keys, tx, legacy):
        upgrade, _, _ = messages(a)
        key = Ed25519PrivateKey.generate()
        updates = [
            evidence_for(key, a, method)[1]
            for method in (b"UpdateClient", b"SubmitMisbehaviour")
        ]
        cases = []
        codes = []
        for ident in (ID, solo, local):
            active = mode != "denied" and (
                ident == local
                or mode == "active"
                or mode == "missing"
                and ident == solo
            )
            if active and ident == solo:
                items = [(upgrade(ident=ident), 25)]
            else:
                items = [
                    (
                        update(ident=ident),
                        (23 if ident == local else 10) if active else 29,
                    )
                    for update in updates
                ]
                if not active or ident != ID:
                    items.append((upgrade(ident=ident), 25 if active else 29))
            for item, code in items:
                cases.append(tx(0, len(cases) + int(mode == "denied"), item))
                codes.append(code)

        prefix = [[]]
        if mode == "denied":
            prefix = [[tx(0, 0, delegate(a, validator, 200000))]] + [
                [] for _ in range(4)
            ]
            codes.insert(0, 0)

        def probes(h):
            if h != len(prefix):
                return []
            return [q for t in cases for q in [*queries(t), msg(8, msg(1, t))]]

        return [*prefix, *[[t] for t in cases]], codes, probes

    print(net, mode)
    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("active", "frozen", "denied", "missing"):
            run(net, mode)
