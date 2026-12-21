"""Black-box tests of the Rattle executable. No external Python packages."""
import hashlib
import json
from pathlib import Path
import subprocess
import unittest

HERE = Path(__file__).resolve().parent
BIN = HERE.parent / "celestia"
NS = "00" * 26 + "0a0b0c"


def fixture(name):
    return json.loads((HERE / "fixtures" / (name + ".json")).read_text())


def cli(*args, data=b"", invalid=False):
    result = subprocess.run([BIN, *map(str, args)], input=data, capture_output=True, timeout=10)
    if result.returncode != (2 if invalid else 0):
        raise AssertionError((args, result.returncode, result.stderr))
    if invalid and result.stdout:
        raise AssertionError("partial output on error")
    return result.stdout


def frame(tx):
    n = len(tx)
    prefix = bytearray()
    while n >= 128:
        prefix.append(128 | (n & 127))
        n >>= 7
    return bytes(prefix) + bytes([n]) + tx


class Conformance(unittest.TestCase):
    def test_sparse(self):
        for case in fixture("sparse")["cases"]:
            data = bytes.fromhex(case["data_hex"])
            encoded = cli("blob", case["namespace_hex"], case["share_version"], "", data=data)
            self.assertEqual(encoded.hex(), "".join(case["shares_hex"]))
            self.assertEqual(cli("unblob", data=encoded), data)

    def test_compact(self):
        for case in fixture("compact")["split_cases"]:
            for ns, kind, parsed in [(1, "tx", "txs"), (4, "pfb", "pfb")]:
                units = case[f"parsed_{parsed}_hex"]
                raw = b"".join(frame(bytes.fromhex(tx)) for tx in units)
                shares = cli("compact", ns, data=raw)
                self.assertEqual(shares.hex(), "".join(case[f"{kind}_shares_hex"]))
                self.assertEqual(cli("uncompact", data=shares), raw)

    def test_commitments(self):
        for c in fixture("commitments")["commitment_cases"]:
            raw = bytes.fromhex(c["data_hex"])
            shares = cli("blob", c["namespace_hex"], c["share_version"], "", data=raw)
            root = cli("commit", c["subtree_root_threshold"], data=shares)
            if c["namespace_hex"] == "00"*28 + "05":
                # go-square v4 added reserved offsets to this namespace.
                # Independently construct the two current shares and their root.
                ns = bytes.fromhex(c["namespace_hex"])
                first = ns + b"\1" + len(raw).to_bytes(4, "big") + bytes(4) + raw[:474]
                second = (ns + bytes(5) + raw[474:]).ljust(512, b"\0")
                self.assertEqual(shares, first + second)
                def leaf(share):
                    digest = hashlib.sha256(b"\0" + ns + share).digest()
                    return hashlib.sha256(b"\0" + ns*2 + digest).digest()
                self.assertEqual(root, hashlib.sha256(b"\1"+leaf(first)+leaf(second)).digest())
            else:
                self.assertEqual(root.hex(), c["commitment_hex"])

    def test_erasure(self):
        for c in fixture("erasure")["cases"]:
            ods = bytes.fromhex("".join(c["ods_shares_hex"]))
            stream = b"" if c["original_width"] == 1 else frame(b"B"*1200)
            self.assertEqual(cli("square", data=stream), ods)
            eds = cli("extend", data=ods)
            self.assertEqual(eds.hex(), "".join(c["extended_shares_hex"]))

    def test_header(self):
        for c in fixture("dah")["cases"]:
            ods = bytes.fromhex("".join(c["ods_shares_hex"]))
            self.assertEqual(cli("hash", data=ods).hex(), c["hash_hex"])
            self.assertEqual(cli("dah", data=ods).hex(), c["proto_hex"])

    def test_layout(self):
        rules = fixture("inclusion-rules")
        for c in rules["used_cases"]:
            out = cli("layout", c["cursor"], c["subtree_root_threshold"], *c["blob_share_lengths"])
            self.assertEqual(list(map(int, out.split())), c["indexes"] + [c["cursor"] + c["shares_used"]])
        for c in rules["next_cases"]:
            out = cli("layout", c["cursor"], c["subtree_root_threshold"], c["blob_share_len"])
            self.assertEqual(int(out.split()[0]), c["next_share_index"])


class Boundaries(unittest.TestCase):
    def test_sparse(self):
        for v, cap in [(0, 478), (1, 458), (2, 36)]:
            signer = bytes(range(20)) if v else b""
            for n in ([36] if v == 2 else [1, cap, cap+1, cap+482, cap+483, 65535]):
                data = bytes(i % 251 for i in range(n))
                shares = cli("blob", NS, v, signer.hex(), data=data)
                self.assertEqual(shares[29], 2*v + 1)
                self.assertEqual(shares[34:34+len(signer)], signer)
                self.assertEqual(len(shares), 512 * (1 + max(0, n-cap+481)//482))
                self.assertEqual(cli("unblob", data=shares), data)

    def test_compact_offsets(self):
        for size in [471, 472, 473, 950, 1600]:
            data = frame(b"x"*size) + frame(b"y"*129)
            shares = cli("compact", 5, data=data)
            self.assertEqual(cli("uncompact", data=shares), data)
            self.assertEqual(int.from_bytes(shares[34:38], "big"), 38)
            self.assertEqual(int.from_bytes(shares[542:546], "big"),
                             size + 2 - 474 + 34 if 474 <= size + 2 < 952 else 0)

    def test_invalid(self):
        shares = cli("blob", NS, 0, "", data=b"a"*500)
        for pos in [0, 29, 30, 512, 541, 1023]:
            bad = bytearray(shares)
            bad[pos] ^= 1
            cli("unblob", data=bad, invalid=True)
        cli("unblob", data=shares[:-1], invalid=True)
        cli("blob", NS, 1, "", data=b"a", invalid=True)
        cli("blob", NS, 2, "00"*20, data=b"a", invalid=True)
        cli("commit", 0, data=shares, invalid=True)
        cli("layout", 2**32-1, 64, 2, invalid=True)
        for bad in [b"\x00", b"\x82", b"\x02x", b"\xff"*6]:
            cli("compact", 1, data=bad, invalid=True)
        txs = bytearray(cli("compact", 1, data=frame(b"tx")))
        txs[37] = 0
        cli("uncompact", data=txs, invalid=True)

    def test_signed_commitment(self):
        ns = bytes.fromhex(NS)
        shares = cli("blob", NS, 1, "ff"*20, data=b"x"*940)
        def digest(x):
            return hashlib.sha256(x).digest()
        nodes = [ns*2 + digest(b"\0"+ns+shares[i:i+512]) for i in (0, 512)]
        parent = ns*2 + digest(b"\1"+b"".join(nodes))
        self.assertEqual(cli("commit", 1, data=shares), digest(b"\0"+parent))


if __name__ == "__main__":
    unittest.main()
