"""Random messages whose texts are not valid UTF-8, compared with Go.

Most fields of the older modules accept such texts. Errors repeat their bytes,
and a failed proposal keeps its error in the state.

To search beyond the fixtures, build the Go oracles (see go_vectors.py) and run
GO_ORACLES=<dir> python3 tests/raw_text.py <seed> [seed after the last one]
"""

import sys

import message_fuzz
import proposal_fuzz
from go_vectors import RECORDS

TEXTS = b"\xff", b"a\xc3", b"\xed\xa0\x80", b"\xf4\x8f\xbf\xbf", b"\x80 "
WRAPPED = "MsgTransfer$|MsgExec$|VoteWeighted$|RecoverClient$|MsgUpdateParams$"


string = message_fuzz.Generator.string


def raw(self, name, custom, me):
    if name not in message_fuzz.SIGNERS and self.chance(0.08):
        return self.pick(*TEXTS)
    return string(self, name, custom, me)


if __name__ == "__main__":
    message_fuzz.Generator.string = raw
    for v in (9, 10, 11):
        if len(sys.argv) > 1:
            for seed in range(int(sys.argv[1]), int(sys.argv[-1]) + 1):
                message_fuzz.check(v, seed, 1200)
                message_fuzz.check(v, seed, 600, WRAPPED)
                proposal_fuzz.check(v, seed, 300)
        else:
            path = RECORDS / f"raw-text-v{v}.json"
            message_fuzz.check(v, v, 480, WRAPPED, path)
            path = RECORDS / f"raw-text-gov-v{v}.json"
            proposal_fuzz.check(v, v, 300, path=path)
