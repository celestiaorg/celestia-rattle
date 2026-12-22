"""Exercise signed safe client queries with ICS23 proofs and staged client state."""

from protocol import msg, num
from safe_queries import request
from signed_client_upgrade import CLIENT, ID, fixture
from signed_scenario import compare


def run(net, case):
    configure, messages, proofs = fixture(net, case)

    def scenario(a, b, keys, tx, legacy):
        path = msg(1, b"upgrade") + msg(1, b"upgradedIBCState/2/upgradedClient")

        def member(id=ID, proof=proofs[0], height=2, value=proofs[6], delay=b""):
            data = (
                msg(1, id)
                + msg(2, proof)
                + msg(3, num(1, 1) + num(2, height))
                + msg(4, path)
                + msg(5, value)
                + delay
            )
            return CLIENT + b"VerifyMembership", data

        upgrade, _, _ = messages(a)
        if case == "normal":
            queries = [
                (CLIENT + b"UpgradedConsensusState", b""),
                member(b"bad"),
                member(b"09-localhost"),
                member(b"07-tendermint-9"),
                member(proof=b""),
                member(proof=b"bad"),
                member(height=5),
                member(height=1),
                member(delay=num(6, 1)),
                member(delay=num(7, 1)),
                member(value=proofs[7]),
                member(proof=proofs[2]),
                member(),
            ]
            cases = [[], *[[tx(0, i, request(a, q))] for i, q in enumerate(queries)]]
            cases += [[tx(0, len(queries), upgrade(), request(a, member()))]]
            codes = [1] * 5 + [0] * 9
        else:
            cases = [[], [tx(0, 0, request(a, member()))]]
            codes = [1]
        return cases, codes, lambda h: []

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for case in ("normal", "expired", "frozen"):
            run(net, case)
