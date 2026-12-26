"""Signers with a compact SEC1 key, which Go does not read.

The fixtures come from Go celestia-app (see go_vectors.py).
"""

import go_vectors
import message_fuzz
import signed_check

compressed = signed_check.public


def compact(key):
    return b"\5" + compressed(key)[1:]


if __name__ == "__main__":
    # The account of each signer is the hash of its compact key.
    signed_check.public = compact
    for v in (9, 10, 11):
        requests, _ = message_fuzz.scenario(1, v, 12, "bank.v1beta1.MsgSend$")
        want = go_vectors.check("compact-keys", v, requests)
        codes = [r[0] for x in want for r in x.get("results", [])]
        assert codes and all(codes)
