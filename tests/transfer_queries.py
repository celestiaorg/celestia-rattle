"""Compare token trace lookups and escrow accounting before and after IBC transfers."""

from hashlib import sha256
from historical import compare_history
from protocol import fields, msg, num
from signed_redelegation import history

TRACE = b"transfer/channel-0/utia"
DIGEST = sha256(TRACE).hexdigest().encode()


def queries():
    yield b"Params", b""
    for page in (b"", num(3, 1) + num(4, 1), num(2, 1), num(5, 1)):
        yield b"DenomTraces", msg(1, page)
    for d in (b"utia", b"atom", b"ibc/" + DIGEST.upper(), b"", b"42"):
        yield b"TotalEscrowForDenom", msg(1, d)
    for p, c in ((b"transfer", b"channel-0"), (b"other", b"channel-7")):
        yield b"EscrowAddress", msg(1, p) + msg(2, c)
    for trace in (TRACE, b"utia", b"", b"x/channel-2/utia", b"transfer/channel-1/"):
        yield b"DenomHash", msg(1, trace)
    for d in (DIGEST, b"ibc/" + DIGEST.upper(), b"00", b"zz", b"abc", b""):
        yield b"DenomTrace", msg(1, d)


def check(net):
    methods = [(b"/ibc.applications.transfer.v1.Query/" + m, d) for m, d in queries()]
    replies = compare_history(history(net), lambda h: methods)
    assert any(
        DIGEST.upper() in dict(fields(next(fields(r))[1])).get(7, b"") for r in replies
    )
    print(net, len(replies), "transfer queries matched")


if __name__ == "__main__":
    for n in ("ibc", "v9-ibc"):
        check(n)
