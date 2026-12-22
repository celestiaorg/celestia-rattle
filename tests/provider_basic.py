"""Compare signed validator and signal errors before any account writes."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send
from test_bonded import OPERATOR


def scenario(a, b, keys, tx, legacy):
    op = OPERATOR.encode()
    invalid = []
    for who in [b"", b"bad", a]:
        invalid.append(
            (
                1,
                any_msg(
                    b"/celestia.signal.v1.MsgSignalVersion", msg(1, who) + num(2, 11)
                ),
            )
        )
    for who in [b"", b"bad", op]:
        invalid.append((1, any_msg(b"/celestia.signal.v1.MsgTryUpgrade", msg(1, who))))
    if not legacy:

        def register(who, host):
            return any_msg(
                b"/celestia.valaddr.v1.MsgSetFibreProviderInfo",
                msg(1, who) + msg(2, host),
            )

        for who in [b"", b"bad", a]:
            invalid.append((2, register(who, b"")))
        for host in [
            b"",
            b"a" * 101,
            b"bad",
            b"host:",
            b":80",
            b"host:0",
            b"host:-3",
            b"host:65536",
            b"h:9223372036854775808",
            b"h:abc",
            b"[::1:123",
            b"::1:123",
            b"[]:80",
            b"[h]x:80",
            b"[h]:1:2",
            b"a]:9",
            b"a[:9",
            b"h:1]",
            b'\t"test\n',
        ]:
            invalid.append((1, register(op, host)))
    raw = [tx(0, 0, item) for _, item in invalid]

    def probes(h):
        return (
            [q for t in raw for q in [msg(8, msg(1, t)), *queries(t)]] if h == 1 else []
        )

    return [[], raw + [tx(0, 0, send(a, b, 1))]], [c for c, _ in invalid] + [0], probes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
