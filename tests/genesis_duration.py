"""Fractional SDK durations must survive genesis, queries and proposal expiry."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from delegate_gas import delegate
from protocol import msg, num
from redelegate_gas import move
from signed_gov import configure, proposal
from signed_registration import register
from signed_rewards import operator
from signed_scenario import compare
from undelegate_gas import unbond


def setup(g, a, b):
    configure(g, a, b)
    g["gov"]["params"].update(
        max_deposit_period="1.500000001s",
        voting_period="2.750000000s",
        expedited_voting_period="0.500s",
    )
    g["slashing"]["params"]["downtime_jail_duration"] = "600.000000001s"
    g["staking"]["params"]["unbonding_time"] = "1814400.875s"
    if "fibre" in g:
        g["fibre"]["params"].update(
            withdrawal_delay="86400.750s",
            payment_promise_timeout="30.000001s",
            shard_retention="14400.010s",
        )


def scenario(a, b, keys, tx, legacy):
    queries = [
        msg(6, msg(1, num(1, i)) + msg(2, b"/cosmos.gov.v1.Query/Proposal"))
        for i in (1, 2)
    ]
    for path in [
        b"cosmos.gov.v1",
        b"cosmos.slashing.v1beta1",
        b"cosmos.staking.v1beta1",
        b"celestia.fibre.v1",
    ]:
        if not legacy or not path.startswith(b"celestia"):
            queries.append(msg(6, msg(2, b"/" + path + b".Query/Params")))
    return (
        [[tx(0, 0, proposal(a, 1000)), tx(0, 1, proposal(a, 100000))]] + [[]] * 9,
        [0, 0],
        lambda h: queries,
    )


def queues(net):
    op = None

    def configure_queues(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        g["staking"]["params"]["unbonding_time"] = "1.999999999s"

    def schedule(a, b, keys, tx, legacy):
        pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        dst = operator(b)
        cases = [
            [tx(0, 0, delegate(a, op, 500000)), tx(1, 0, register(b, pub))],
            [tx(0, 1, move(a, op, dst, 123456)), tx(0, 2, unbond(a, op, 200000))],
        ] + [[]] * 8
        queries = [
            msg(
                6,
                msg(1, msg(1, a)) + msg(2, b"/cosmos.staking.v1beta1.Query/" + method),
            )
            for method in (b"DelegatorUnbondingDelegations", b"Redelegations")
        ]
        return cases, [0, 0, 0, 0], lambda h: queries

    compare(net, schedule, configure_queues)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, setup)
        queues(net)
