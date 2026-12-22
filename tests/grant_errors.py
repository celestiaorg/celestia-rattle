"""Error precedence and rollback for SDK authorization creation and revocation."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    prefix = b"/cosmos.authz.v1beta1."

    def grant(auth, who=b, expiry=b""):
        body = (msg(1, auth) if auth else b"") + expiry
        return any_msg(prefix + b"MsgGrant", msg(1, a) + msg(2, who) + msg(3, body))

    def generic(target=b"/cosmos.bank.v1beta1.MsgSend"):
        return any_msg(prefix + b"GenericAuthorization", msg(1, target))

    def revoke(who=b, url=b""):
        return any_msg(prefix + b"MsgRevoke", msg(1, a) + msg(2, who) + msg(3, url))

    def limit(n):
        return msg(1, msg(1, b"utia") + msg(2, n))

    def spend(body):
        return grant(any_msg(b"/cosmos.bank.v1beta1.SendAuthorization", body))

    def stake(kind, n=None):
        return grant(
            any_msg(
                b"/cosmos.staking.v1beta1.StakeAuthorization",
                (limit(n) if n is not None else b"") + num(4, kind),
            )
        )

    cases = [
        (7, grant(generic(), a)),
        (7, grant(generic(), a.upper())),
        (7, revoke(a)),
        (7, grant(generic(), b"bad")),
        (7, revoke(b"bad")),
        (18, revoke()),
        (29, grant(None)),
        (1, grant(generic(b""))),
        (29, grant(generic(b"not-a-route"))),
        (10, spend(b"")),
        (10, spend(limit(b"-4"))),
        (10, spend(limit(b"0"))),
        (111222, spend(limit(b""))),
        (8, spend(limit(b"50") + msg(2, b) * 2)),
        (4, stake(0)),
        (12, stake(1, b"-4")),
        (111222, stake(99)),
        (3, grant(generic(), expiry=msg(2, num(1, 123)))),
        (0, grant(generic())),
        (0, revoke(url=b"/cosmos.bank.v1beta1.MsgSend")),
        (0, grant(generic(b"/cosmos.authz.v1beta1.MsgExec"))),
        (0, grant(generic(b"/cosmos.staking.v1beta1.MsgUpdateParams"))),
        (
            0,
            grant(
                generic(b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool")
            ),
        ),
    ]
    raw = [tx(0, i, t) for i, (_, t) in enumerate(cases)]

    def probe(h):
        if h != 1:
            return []
        return [q for t in raw for q in [*queries(t), msg(8, msg(1, t))]]

    return (
        [[], raw + [tx(0, len(raw), send(a, b, 1))]],
        [n for n, _ in cases] + [0],
        probe,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
