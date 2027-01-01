"""Compare how a membership query names a wrong client identifier with Go."""

from protocol import msg, num
from signed_scenario import compare

PATH = b"/ibc.core.client.v1.Query/VerifyMembership"
CLIENTS = [
    b"\xff",
    b"a\x80",
    b"0123456789\xff",
    "\U0010ff81".encode(),
    b"07-tendermint-",
    b"07-tendermint-abc",
    b"07-tendermint-x",
    b"07-tendermint-+1",
    b"07-tendermint-00",
    b"07-tendermint-" + b"9" * 20,
    b"07-tendermint-" + b"9" * 21,
    b"-12345678",
    b"a.b-c-123",
    b"09-localhost",
    b"09-localhost-0",
    b"06-solomachine-0",
]
PROOF = msg(2, b"p") + msg(3, num(2, 1)) + msg(4, msg(1, b"ibc")) + msg(5, b"v")


def scenario(*_):
    def queries(_height):
        return [msg(6, msg(1, msg(1, c) + PROOF) + msg(2, PATH)) for c in CLIENTS]

    return [[]], [], queries


if __name__ == "__main__":
    for version in (9, 10, 11):
        rows = compare(
            "v9-empty" if version == 9 else "empty",
            scenario,
            recorded="membership-clients",
            version=version,
        )
        print(version, len(CLIENTS), "identifiers")
        assert rows
