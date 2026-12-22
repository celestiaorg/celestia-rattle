"""Check Fibre duration limits at nanosecond precision."""

from protocol import msg, num
from signed_spend import any_msg
from signed_scenario import compare
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def update(
        signer=a,
        window=4,
        budget=1000,
        delay=(43800, 0),
        timeout=(600, 0),
        retention=(600, 0),
    ):
        def dur(tag, pair):
            s, n = pair
            return msg(tag, num(1, s % (1 << 64)) + num(2, n % (1 << 64)))

        params = (
            dur(1, delay)
            + dur(2, timeout)
            + num(3, window)
            + dur(4, retention)
            + num(5, budget)
        )
        return any_msg(
            b"/celestia.fibre.v1.MsgUpdateFibreParams", msg(1, signer) + msg(2, params)
        )

    invalid = [
        update(signer=b"bad"),
        update(window=0, retention=(0, 0)),
        update(budget=0),
    ]
    for field, lo, hi in [
        ("delay", 43800, 604800),
        ("timeout", 600, 43200),
        ("retention", 600, 604800),
    ]:
        for duration in [
            (lo - 1, 999999999),
            (hi, 1),
            (0, 0),
            (-1, -1),
            (0, 1),
            (0, 1234),
        ]:
            invalid.append(update(**{field: duration}))
    raw = [tx(0, 0, t) for t in invalid]

    # Boundary values pass ante, then the router rejects the non-governance signer.
    authorized_only = [
        update(),
        update(delay=(604800, 0), timeout=(43200, 0), retention=(604800, 0)),
        any_msg(
            b"/celestia.blob.v1.MsgUpdateBlobParams",
            msg(1, a) + msg(2, num(1, 8) + num(2, 64)),
        ),
    ]
    attempts = [tx(0, i, t) for i, t in enumerate(authorized_only)]

    def probes(h):
        return (
            [q for t in raw + attempts for q in [msg(8, msg(1, t)), *queries(t)]]
            if h == 1
            else []
        )

    return (
        [[], raw + attempts + [tx(0, len(attempts), send(a, b, 1))]],
        [7] + [1] * (len(raw) - 1) + [4, 4, 4, 0],
        probes,
    )


if __name__ == "__main__":
    compare("empty", scenario)
