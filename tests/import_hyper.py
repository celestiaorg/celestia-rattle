"""Hyperlane, Warp and zkISM genesis with live queries and sequence continuation."""

from hyper_queries import LISTS, CORE, POST, ISM, ZK, WARP, probe
from import_channels import encoded
from protocol import msg, num, fields, frame, oracle
from signed_check import execute
import json
from signed_warp import identifier
from signed_scenario import compare
from signed_spend import any_msg


def ident(prefix, kind=0, index=0):
    return identifier(prefix, kind, index).decode()


mailbox = ident(b"hyperlane")
ism = ident(b"router_ism")
zk = ident(b"router_ism", 42, 7)
hook = ident(b"router_post_dispatch")
merkle = ident(b"router_post_dispatch", 3, 1)
igp = ident(b"router_post_dispatch", 4, 2)
token = ident(b"router_app", 1)
validator = "0x" + "AB" * 20
mid = "0x" + "12" * 32


def configure(g, a, b):
    owner = a.decode()
    h = g["hyperlane"]
    h.update(
        ism_sequence="8",
        post_dispatch_sequence="3",
        app_sequence="1",
        mailboxes=[
            dict(
                id=mailbox,
                owner=owner,
                message_sent=3,
                message_received=5,
                default_ism=zk,
                default_hook=hook,
                required_hook=merkle,
                local_domain=100,
            )
        ],
        messages=[dict(mailbox_id="0", message_id=mid)],
    )
    h["ism_genesis"].update(
        isms=[],
        validator_storage_locations=[
            dict(
                mailbox_id="0",
                validator_address=validator,
                index="1",
                storage_location="s3://test",
            )
        ],
    )
    h["post_dispatch_genesis"].update(
        noop_hooks=[dict(id=hook, owner=owner)],
        merkle_tree_hooks=[
            dict(
                id=merkle,
                owner=owner,
                mailbox_id=mailbox,
                tree=dict(
                    branch=[encoded(bytes([i]) * 32) for i in range(32)], count=3
                ),
            )
        ],
        igps=[
            dict(
                id=igp,
                owner=owner,
                denom="utia",
                claimable_fees=[dict(denom="utia", amount="15")],
            )
        ],
        igp_gas_configs=[
            dict(
                igp_id="2",
                remote_domain=1,
                gas_oracle=dict(token_exchange_rate="1000", gas_price="1234"),
                gas_overhead="500",
            )
        ],
    )
    g["warp"].update(
        tokens=[
            dict(
                id=token,
                owner=owner,
                token_type="HYP_TOKEN_TYPE_COLLATERAL",
                origin_mailbox=mailbox,
                origin_denom="utia",
                collateral_balance="3000",
                ism_id=zk,
            )
        ],
        remote_routers=[
            dict(
                token_id="0",
                remote_router=dict(receiver_domain=1, receiver_contract=mid, gas="123"),
            )
        ],
    )
    g["zkism"].update(
        isms=[
            dict(
                id=zk,
                owner=owner,
                state=encoded(bytes(32)),
                merkle_tree_address=encoded(bytes(20)),
                groth16_vkey=encoded(b"ab"),
                state_transition_vkey=encoded(bytes(range(32))),
                state_membership_vkey=encoded(bytes(32)),
            )
        ],
        messages=[dict(id=zk, messages=[mid, "aa" * 32])],
        submissions=[dict(id=zk, submitted=True)],
    )


def scenario(a, b, keys, tx, legacy):
    def key(addr):
        return msg(1, addr.encode())

    def queries(h):
        methods = [(s, m, b"") for s, m in LISTS] + [
            (CORE, "Delivered", key(mailbox) + msg(2, mid.encode())),
            (POST, "DestinationGasConfigs", key(igp)),
            (WARP, "RemoteRouters", key(token)),
            (ZK, "Messages", key(zk)),
            (
                ISM,
                "AnnouncedStorageLocations",
                key(mailbox) + msg(2, validator.encode()),
            ),
        ]
        return [probe(s, m, v, h) for s, m, v in methods]

    create = any_msg(
        b"/hyperlane.core.v1.MsgCreateMailbox",
        msg(1, a) + num(2, 6) + msg(3, zk.encode()) + msg(4, hook.encode()),
    )
    return [[], [tx(0, 0, create)]], [0], queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario, configure)
        values = [
            dict(fields(next(fields(r))[1])).get(7, b"")
            for q, r, _ in records
            if next(fields(q))[0] == 6
        ]
        assert all(values)
        assert b"s3://test" in values[-1]
        assert ident(b"hyperlane", 0, 1).encode() in values[12]

        init = dict(fields(next(fields(records[0][0]))[1]))
        for which in [
            "Noop",
            "Routing",
            "MessageIdMultisig",
            "MerkleRootMultisig",
            "messages",
            "submissions",
            "nil",
        ]:
            g = json.loads(init[5])
            if which in ["messages", "submissions"]:
                g["zkism"]["isms"] = []
                g["zkism"]["messages" if which == "submissions" else "submissions"] = []
            elif which == "nil":
                del g["hyperlane"]["post_dispatch_genesis"]["igps"]
            else:
                g["hyperlane"]["ism_genesis"]["isms"] = [
                    {
                        "@type": "/hyperlane.core.interchain_security.v1."
                        + which
                        + "Ism",
                        "id": ism,
                    }
                ]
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
