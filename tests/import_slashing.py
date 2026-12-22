"""Restore signing windows across 64-bit words and 1024-bit chunk boundaries."""

from protocol import fields, msg
from signed_scenario import compare
from test_slashing import PREFIX, CONS


def check(net, tombstone):
    consensus = (
        CONS
        if net == "empty"
        else b"celestiavalcons13w4gjvftz8sm9mkjneh6guw2jlc9xzjzhnnxlz"
    )

    def configure(g, a, b):
        s = g["slashing"]
        addr = consensus.decode()
        info = dict(
            address=addr,
            start_height="-3",
            index_offset="1023",
            jailed_until="2020-01-01T00:00:00.0123Z",
            tombstoned=tombstone,
            missed_blocks_counter="5",
        )
        s["signing_infos"] = [dict(address=addr, validator_signing_info=info)]
        bits = [
            dict(index=str(i), missed=value)
            for i, value in [
                (0, True),
                (63, True),
                (64, True),
                (1023, True),
                (1024, True),
                (2048, False),
                (1050, True),
                (1050, False),
            ]
        ]
        s["missed_blocks"] = [dict(address=addr, missed_blocks=bits)]

    def scenario(a, b, keys, tx, legacy):
        return (
            [[]] * 5,
            [],
            lambda h: [
                msg(6, msg(1, msg(1, consensus)) + msg(2, PREFIX + b"SigningInfo")),
                msg(6, msg(2, PREFIX + b"SigningInfos")),
            ],
        )

    rows = compare(net, scenario, configure)
    infos = [
        dict(fields(dict(fields(dict(fields(next(fields(a))[1]))[7]))[1]))
        for q, a, _ in rows
        if b"/SigningInfo" in q and not b"SigningInfos" in q
    ]
    assert [x[6] for x in infos] == [5, 4, 3, 3, 3], infos
    assert all(x.get(5, 0) == tombstone for x in infos)


if __name__ == "__main__":
    for name in ("empty", "v9-empty"):
        for tombstone in (False, True):
            check(name, tombstone)
