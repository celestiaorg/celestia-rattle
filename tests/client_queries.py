"""Compare historical IBC client, status and consensus state indexes."""

from historical import compare_history
from protocol import fields, msg, num
from signed_redelegation import history

CLIENT = b"/ibc.core.client.v1.Query/"
CONN = b"/ibc.core.connection.v1.Query/"
CHAN = b"/ibc.core.channel.v1.Query/"
TM = b"07-tendermint-0"


def probes(rev, height):
    for name in (TM, b"09-localhost", b"07-tendermint-1", b"bad"):
        key = msg(1, name)
        yield CLIENT + b"ClientState", key
        yield CLIENT + b"ClientStatus", key
        yield CONN + b"ClientConnections", key
        yield CLIENT + b"ConsensusState", key + num(4, 1)
        yield CLIENT + b"ConsensusState", key + num(2, rev) + num(3, height)
        yield CLIENT + b"ConsensusState", key
    for page in (b"", num(3, 1), num(2, 1) + num(3, 2) + num(4, 1), num(5, 1)):
        yield CLIENT + b"ClientStates", msg(1, page)
        for name in (b"ConsensusStates", b"ConsensusStateHeights"):
            yield CLIENT + name, msg(1, TM) + msg(2, page)
    for i in (0, 9):
        key = msg(1, f"connection-{i}".encode())
        yield CONN + b"ConnectionClientState", key
        yield CONN + b"ConnectionConsensusState", key + num(2, rev) + num(3, height)
        key = msg(1, b"transfer") + msg(2, f"channel-{i}".encode())
        yield CHAN + b"ChannelClientState", key
        yield CHAN + b"ChannelConsensusState", key + num(3, rev) + num(4, height)


def check(net, rev, h):
    methods = list(probes(rev, h))
    replies = compare_history(
        history(net), lambda _: methods, ibc_fixture=net == "ibc-edge"
    )
    successes = set()
    for i, r in enumerate(replies):
        response = dict(fields(next(fields(r))[1]))
        if 7 in response:
            successes.add(methods[i % len(methods)][0])
    print(net, len(replies), "client queries matched")
    assert set(k for k, _ in methods) == successes, (
        set(k for k, _ in methods) - successes
    )


if __name__ == "__main__":
    check("ibc", 2, 4)
    check("v9-ibc", 2, 6)
    check("ibc-edge", 1, 2)
