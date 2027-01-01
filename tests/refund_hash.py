"""Texts for a refund of a token whose hash is not hexadecimal.

Go names the first wrong byte also when the length is odd.
"""

from forward_refund import check

if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("ibc/xyz", "ibc/zz", "ibc/abc"):
            for timeout in (False, True):
                check(net, mode, 3, timeout)
