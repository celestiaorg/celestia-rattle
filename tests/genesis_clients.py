"""Create, update and connect Tendermint and solo-machine clients before block one."""

from base64 import b64encode
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from genesis_transfers import run
from import_grants import when
from functools import partial
from protocol import msg, num
from signed_spend import any_msg


def cases(net, sender, recipient, create):
    key = Ed25519PrivateKey.generate()
    new = Ed25519PrivateKey.generate()
    prefix = "/ibc.lightclients.solomachine.v3."
    client = "/ibc.core.client.v1.Msg"
    first = "06-solomachine-0"
    owner = sender.decode()

    def public(k):
        pk = k.public_key().public_bytes_raw()
        url = "/cosmos.crypto.ed25519.PubKey"
        return {"@type": url, "key": b64encode(pk).decode()}, any_msg(
            url.encode(), msg(1, pk)
        )

    def register(frozen=False, mismatch=False):
        typ = prefix + "ConsensusState"
        pk, wire = public(key)
        consensus = dict(public_key=pk, diversifier="chain", timestamp="10")
        base = msg(1, wire) + msg(2, b"chain")
        state = {
            "@type": prefix + "ClientState",
            "consensus_state": consensus,
            "sequence": "1",
            "is_frozen": frozen,
        }
        raw = num(1, 1) + (num(2, 1) if frozen else b"") + msg(3, base + num(3, 10))
        url = client + "CreateClient"
        other = dict(consensus, **{"@type": typ})
        if mismatch:
            other["timestamp"] = "11"
        body = (
            msg(1, any_msg(state["@type"].encode(), raw))
            + msg(2, any_msg(typ.encode(), base + num(3, int(other["timestamp"]))))
            + msg(3, sender)
        )
        return {
            "@type": url,
            "client_state": state,
            "consensus_state": other,
            "signer": owner,
        }, any_msg(url.encode(), body)

    def update(old, next_key, seq, valid=True):
        pk, wire = public(next_key)
        doc = (
            num(1, seq)
            + num(2, 10 + seq)
            + msg(3, b"chain")
            + msg(4, b"solomachine:header")
            + msg(5, msg(1, wire) + msg(2, b"chain"))
        )
        signature = msg(1, num(1, 1) + msg(2, old.sign(doc if valid else doc + b".")))
        typ = prefix + "Header"
        header = {
            "@type": typ,
            "timestamp": str(10 + seq),
            "signature": b64encode(signature).decode(),
            "new_public_key": pk,
            "new_diversifier": "chain",
        }
        raw = num(1, 10 + seq) + msg(2, signature) + msg(3, wire) + msg(4, b"chain")
        url = client + "UpdateClient"
        body = (
            msg(1, first.encode()) + msg(2, any_msg(typ.encode(), raw)) + msg(3, sender)
        )
        return {
            "@type": url,
            "client_id": first,
            "client_message": header,
            "signer": owner,
        }, any_msg(url.encode(), body)

    def connect(id=first):
        url = "/ibc.core.connection.v1.MsgConnectionOpenInit"
        cp = dict(client_id="07-tendermint-2", prefix=dict(key_prefix="aWJj"))
        peer = msg(1, b"07-tendermint-2") + msg(3, msg(1, b"ibc"))
        body = msg(1, id.encode()) + msg(2, peer) + msg(5, sender)
        return {
            "@type": url,
            "client_id": id,
            "counterparty": cp,
            "signer": owner,
        }, any_msg(url.encode(), body)

    def tendermint(frozen=False, expired=False):
        from signed_client_errors import execution

        legacy = net == "v9-empty"
        txs, _, _ = execution(
            sender, recipient, None, lambda who, seq, item: item, legacy
        )
        start = 1792048738 if legacy else 1791955755
        tm = "/ibc.lightclients.tendermint.v1."
        height = dict(revision_number="2", revision_height="1")
        state = {
            "@type": tm + "ClientState",
            "chain_id": "test-2",
            "trust_level": {"numerator": "1", "denominator": "3"},
            "trusting_period": "1000s",
            "unbonding_period": "2000s",
            "max_clock_drift": "2s",
            "frozen_height": height if frozen else {},
            "latest_height": height,
            "proof_specs": [{}],
        }
        consensus = {
            "@type": tm + "ConsensusState",
            "timestamp": when(1 if expired else start),
            "root": {"hash": b64encode(b"root").decode()},
        }
        return {
            "@type": client + "CreateClient",
            "client_state": state,
            "consensus_state": consensus,
            "signer": owner,
        }, txs[3 if expired else 4 if frozen else 5][0]

    solo = register()
    rotate = update(key, new, 1)
    return [
        ("tendermint", [[create, tendermint()]], True),
        ("mixed", [[solo, tendermint()], [connect("07-tendermint-1"), create]], True),
        ("tm frozen", [[tendermint(frozen=True)]], False),
        ("expired", [[tendermint(expired=True)]], False),
        ("solo", [[solo, create]], True),
        ("connect", [[create, solo], [connect()]], True),
        (
            "two clients",
            [[solo, solo, create], [connect("06-solomachine-1"), connect()]],
            True,
        ),
        ("rotate", [[create, solo, rotate]], True),
        (
            "rotate twice",
            [[solo, rotate], [update(new, key, 2), connect(), create]],
            True,
        ),
        ("no client", [[connect()]], False),
        ("missing update", [[rotate]], False),
        ("mismatch", [[register(mismatch=True)]], False),
        ("frozen", [[register(frozen=True)]], False),
        ("invalid update", [[solo, update(key, new, 1, False)]], False),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, partial(cases, net))
