"""Sign cross-module Hyperlane initialization transactions at height zero."""

from base64 import b64encode

from genesis_transfers import run
from protocol import msg, num
from signed_spend import any_msg
from signed_warp import identifier
from staged_ism import CREATE, fixture


def cases(sender, recipient, create, legacy=False):
    def call(module, method, signer="owner", **kwargs):
        url = f"/hyperlane.{module}.v1.Msg{method}"
        body = msg(1, sender)
        for i, v in enumerate(kwargs.values(), 2):
            body += num(i, v) if isinstance(v, int) else msg(i, v.encode())
        return {"@type": url, signer: sender.decode(), **kwargs}, any_msg(
            url.encode(), body
        )

    post = "core.post_dispatch"
    ism = call("core.interchain_security", "CreateNoopIsm", "creator")
    hook = call(post, "CreateNoopHook")
    igp = call(post, "CreateIgp", denom="utia")
    box = call(
        "core",
        "CreateMailbox",
        local_domain=5,
        default_ism=identifier(b"router_ism").decode(),
        default_hook=identifier(b"router_post_dispatch").decode(),
    )
    mid = identifier(b"hyperlane").decode()
    merkle = call(post, "CreateMerkleTreeHook", mailbox_id=mid)
    collateral = call(
        "warp", "CreateCollateralToken", origin_mailbox=mid, origin_denom="utia"
    )
    token = call("warp", "CreateSyntheticToken", origin_mailbox=mid)
    source = fixture(("v9-" if legacy else "") + "zkism-forwarding")
    keys = [
        "state",
        "merkle_tree_address",
        "groth16_vkey",
        "state_transition_vkey",
        "state_membership_vkey",
    ]

    def security_message(source):
        return (
            {
                "@type": CREATE.decode(),
                "creator": sender.decode(),
                **{k: b64encode(source[i]).decode() for i, k in enumerate(keys, 2)},
            },
            any_msg(
                CREATE,
                msg(1, sender) + b"".join(msg(i, source[i]) for i in range(2, 7)),
            ),
        )

    security = security_message(source)
    incompatible = security_message(
        fixture(("" if legacy else "v9-") + "zkism-forwarding")
    )
    zkbox = call(
        "core",
        "CreateMailbox",
        local_domain=17,
        default_ism=identifier(b"router_ism", 42).decode(),
    )
    setup = [create, ism, hook, box]
    return [
        ("ism", [[create, ism]], True),
        ("hook", [[create, hook]], True),
        ("igp", [[create, igp]], True),
        ("mailbox", [setup], True),
        ("tree", [setup, [merkle]], True),
        ("collateral", [setup, [collateral]], True),
        ("synthetic", [setup, [token]], True),
        ("multiple", [[ism, hook], [box, merkle], [create, token, collateral]], True),
        ("other version", [[create, incompatible]], False),
        ("zkism", [[create, security]], True),
        ("zk mailbox", [[security], [create, zkbox]], True),
        ("missing ism", [[create, box]], False),
        ("missing hook", [[create, ism, box]], False),
        ("missing mailbox", [[create, merkle]], False),
        ("missing collateral origin", [[create, collateral]], False),
        ("missing origin", [[create, token]], False),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, lambda *args, legacy=net == "v9-empty": cases(*args, legacy=legacy))
