"""Generated module queries inside transactions, compared with Go.

To search beyond the fixtures, build the Go oracles (see go_vectors.py) and run
GO_ORACLES=<dir> python3 tests/module_query_fuzz.py <seed>
"""

from pathlib import Path
import re
import sys

import message_fuzz as fuzz
from protocol import msg, num

SAFE = r'"(/(?:cosmos\.(?:auth|bank|staking)\.v1beta1|cosmos\.circuit\.v1|ibc\.core\.client\.v1)\.Query/\w+)"'
PATHS = [m.encode() for m in re.findall(SAFE, Path("src/routes.rt").read_text())]
QUERY = "MsgModuleQuerySafe"
WRITES = (
    "MsgDelegate|MsgUndelegate|MsgBeginRedelegate|MsgCreateValidator|MsgSend$|Circuit"
)


class Queries(fuzz.Generator):
    """Fill the queries with plausible addresses, names and pages."""

    def plain(self, ty, me, depth):
        if not fuzz.TYPES[ty][0].endswith(QUERY) or self.chance(0.05):
            return super().plain(ty, me, depth)
        out = msg(1, me)
        for _ in range(self.pick(1, 1, 1, 2, 3)):
            path = self.pick(*PATHS)
            out += msg(2, msg(1, path) + msg(2, self.request(path.decode(), me)))
        return out

    def request(self, path, me):
        service, method = path.split(".")[1], path.rsplit("/")[-1]
        users = (me, me, *self.others, fuzz.GOV, b"x", b"")
        op = self.validator
        if method == "VerifyMembership":
            height = num(1, self.pick(0, 1)) + num(2, self.pick(1, 2, 100))
            return (
                msg(1, self.pick(b"07-tendermint-0", b"07-tendermint-0", b"x"))
                + msg(2, self.pick(b"", b"x", b"\x0a\x00", b"\x0b\x0c"))
                + msg(3, height)
                + msg(4, msg(1, b"a"))
                + msg(5, b"v")
            )
        if service == "staking":
            user = self.pick(*users)
            parts = [self.pick(op, op, op, user), self.pick(op, user), op]
            if method.startswith("Delegator") or method in (
                "Delegation",
                "UnbondingDelegation",
                "Redelegations",
            ):
                parts = [user, self.pick(op, op, op, op, *users), op]
            if method == "Validators":
                states = b"", b"BOND_STATUS_BONDED", b"BOND_STATUS_UNBONDED", b"x"
                parts[0] = self.pick(*states)
            if method == "HistoricalInfo":
                return num(1, self.pick(0, 1, 2, 3, 99, 2**63))
            count = self.pick(0, 1, 2, 3)
            out = b"".join(msg(i + 1, v) for i, v in enumerate(parts[:count]))
        elif service == "auth":
            names = b"gov", b"mint", b"x"
            out = self.pick(
                b"",
                msg(1, self.pick(*users)),
                num(1, self.pick(0, 1, 2, 5, 2**63)),
                msg(1, self.pick(*names)),
            ) + self.pick(b"", b"", num(2, self.pick(1, 3)))
        else:
            first = self.pick(*users), b"utia", b"x"
            out = self.pick(
                b"", msg(1, b"utia") + msg(1, b"atom"), *(msg(1, v) for v in first)
            ) + self.pick(b"", *(msg(2, v) for v in (b"utia", b"atom", b"x!")))
        if self.chance(0.35):
            page = [
                msg(1, self.pick(b"x", b"\0", me)),
                num(2, self.pick(0, 1, 5, 2**63)),
                num(3, self.pick(0, 1, 2, 100, 2**64 - 1)),
                num(4, 1),
                num(5, 1),
            ]
            page = b"".join(v for v in page if self.chance(0.3))
            out += msg(self.pick(1, 2, 3, 4), page)
        return out


if __name__ == "__main__":
    fuzz.Generator = Queries
    for v in (9, 10, 11):
        pattern = f"{QUERY}|{WRITES}"
        if len(sys.argv) > 1:
            fuzz.check(v, int(sys.argv[1]), 720, pattern)
        else:
            path = fuzz.RECORDS / f"module-query-fuzz-v{v}.json"
            fuzz.check(v, 3, 720, pattern, path)
