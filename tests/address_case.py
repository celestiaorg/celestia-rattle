"""Generated messages with addresses in uppercase, compared with Go.

Bech32 allows a text that is all uppercase. Go stores some addresses as sent and
encodes others again. To search beyond the fixtures, build the Go oracles (see
go_vectors.py) and run
GO_ORACLES=<dir> python3 tests/address_case.py <seed>
"""

import sys

import message_fuzz as fuzz


class Uppercase(fuzz.Generator):
    def string(self, name, custom, me):
        text = super().string(name, custom, me)
        if not text.startswith((b"celestia1", b"celestiavaloper1")):
            return text
        if self.chance(0.02):
            # This letter equals a K for strings.EqualFold, but not for Bech32.
            return text.replace(b"k", "\u212a".encode())
        return text.upper() if self.chance(0.6) else text


if __name__ == "__main__":
    fuzz.Generator = Uppercase
    for v in (9, 10, 11):
        if len(sys.argv) > 1:
            fuzz.check(v, int(sys.argv[1]), 720, "")
            continue
        for name, pattern in ("all", ""), ("allowances", "Grant|Revoke|MsgTransfer"):
            path = fuzz.RECORDS / f"address-case-{name}-v{v}.json"
            fuzz.check(v, 1, 720, pattern, path)
