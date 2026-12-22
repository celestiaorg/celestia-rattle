"""Settle payment promises held by imported governance proposals."""

from hashlib import sha256
from cryptography.hazmat.primitives.asymmetric import ec
from delegate_gas import delegate
from genesis_promises import cases
from gov_escrow import proposals
from protocol import fields, msg
from signed_check import address, bech32
from signed_scenario import compare


def run(delegated=False):
    owner = ec.generate_private_key(ec.SECP256K1())
    signer = address(owner)
    gov = bech32(sha256(b"gov").digest()[:20])
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

        def funds(n):
            return dict(denom="utia", amount=str(n))

        holder = bech32(sha256(b"fibre").digest()[:20])
        bank = g["bank"]
        bank["balances"].append(dict(address=holder.decode(), coins=[funds(1500000)]))
        supply = next(c for c in bank["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + 1500000)
        g["fibre"]["escrow_accounts"] = [
            dict(
                signer=signer.decode(),
                balance=funds(1500000),
                available_balance=funds(1500000),
            )
        ]
        items = {
            name: txs[0][-1][0]
            for name, txs, _ in cases(a if delegated else gov, b, None, owner)
            if name in ("funded", "pending", "timeout payout")
        }
        payment = items["funded"]
        timeout = items["timeout payout"]
        actions = [
            [items["pending"]],
            [payment, payment],
            [payment],
            [payment],
            [timeout],
            [timeout],
        ]
        if delegated:
            g["authz"]["authorization"] = [
                dict(
                    granter=a.decode(),
                    grantee=gov.decode(),
                    authorization={
                        "@type": "/cosmos.authz.v1beta1.GenericAuthorization",
                        "msg": item["@type"],
                    },
                )
                for item in [payment, timeout]
            ]
            actions = [
                [
                    {
                        "@type": "/cosmos.authz.v1beta1.MsgExec",
                        "grantee": gov.decode(),
                        "msgs": batch,
                    }
                ]
                for batch in actions
            ]
        proposals(g, a, gov, 1791955755, actions, "promise")

    def scenario(a, b, keys, tx, legacy):
        probes = [
            msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals")),
            msg(
                6,
                msg(1, msg(1, signer))
                + msg(2, b"/celestia.fibre.v1.Query/EscrowAccount"),
            ),
        ]
        return (
            [[tx(0, 0, delegate(a, validator, 200000))]] + [[] for _ in range(10)],
            [0],
            lambda h: probes,
        )

    records = compare("empty", scenario, configure)
    results = [
        b"proposal_passed" in e
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for k, e in fields(next(fields(r))[1])
        if k == 1 and b"active_proposal" in e
    ]
    assert results == [False, False, True, False, True, False], results


if __name__ == "__main__":
    run()
    run(True)
