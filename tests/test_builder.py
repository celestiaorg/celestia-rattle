"""Mixed-square compatibility and adversarial boundary cases."""
import unittest
from test import cli, fixture, frame


def stream(hexes):
    return b"".join(frame(bytes.fromhex(x)) for x in hexes)


def blob(ns, payload, version=0):
    raw = b"\x0a" + frame(ns.to_bytes(28, "big")) + b"\x12" + frame(payload)
    if version:
        raw += bytes([24, version, 42, 20]) + bytes(range(20))
    return b"\x12" + frame(raw)


def payment(*blobs, tx=b"payment"):
    return frame(b"\x0a" + frame(tx) + b"".join(blobs) + b"\x1a\x04BLOB")


class Builder(unittest.TestCase):
    def test_reference_build(self):
        for c in fixture("builders")["cases"]:
            with self.subTest(case=c["label"]):
                data = stream(c["input_txs_hex"])
                args = (c["max_square_size"], c["subtree_root_threshold"])
                self.assertEqual(cli("included", *args, data=data), stream(c["included_txs_hex"]))
                square = cli("build", *args, data=data)
                self.assertEqual(square.hex(), "".join(c["build_square_shares_hex"]))
                result = cli("construct", *args, data=data, invalid=c["construct_error"])
                if not c["construct_error"]:
                    self.assertEqual(result.hex(), "".join(c["construct_square_shares_hex"]))

    def test_reference_deconstruct(self):
        for c in fixture("deconstruct")["cases"]:
            with self.subTest(case=c["label"]):
                square = bytes.fromhex("".join(c["square_shares_hex"]))
                self.assertEqual(cli("deconstruct", 64, data=square), stream(c["deconstructed_txs_hex"]))

    def test_admission_is_atomic(self):
        big = payment(blob(400, b"a"), blob(500, b"b"*1000))
        tx = frame(b"ordinary")
        self.assertEqual(cli("included", 2, 64, data=big+tx), tx)
        self.assertEqual(cli("build", 2, 64, data=big+tx), cli("square", data=tx))
        cli("construct", 2, 64, data=big, invalid=True)
        self.assertEqual(cli("included", 1, 64, data=frame(b"x"*473)+tx), tx)

    def test_sort_align_and_signers(self):
        first = payment(blob(900, b"A"), blob(300, b"B"*459, 1))
        second = payment(blob(900, b"C"*36, 2), blob(600, b"D"*1500))
        ordered = frame(b"normal")+first+second
        square = cli("construct", 8, 1, data=ordered)
        self.assertEqual(cli("deconstruct", 1, data=square), ordered)
        self.assertEqual(cli("build", 8, 1, data=first+frame(b"normal")+second), square)
        self.assertEqual(len(cli("hash", data=square)), 32)
        self.assertEqual(square[8*512+34], ord("A"))
        self.assertEqual(square[9*512+54], ord("C"))

    def test_padding_and_worst_case_indexes(self):
        # A three-byte index pushes the framed payment over 474 bytes.
        for n in range(455, 468):
            tx = payment(blob(400, b"X"*600), tx=b"a"*n)
            ods = cli("build", 4, 1, data=tx)
            self.assertEqual(cli("deconstruct", 1, data=ods), tx)
            self.assertEqual(ods[2*512+34], ord("X"))
        tx = frame(b"ordinary")+payment(blob(400, b"X"), blob(500, b"Y"*1600))
        ods = cli("construct", 4, 1, data=tx)
        self.assertEqual(ods[3*512:4*512], (400).to_bytes(29, "big")+b"\1"+bytes(482))
        self.assertEqual(cli("deconstruct", 1, data=ods), tx)

    def test_reject_malformed(self):
        for bad in [b"\x80", b"\xff"*10, b"\x00", payment(blob(300, b""))]:
            cli("build", 4, 64, data=bad, invalid=True)
        for width in (0, 3, 1024):
            cli("build", width, 64, invalid=True)
        valid = cli("construct", 4, 64, data=payment(blob(400, b"A"), blob(500, b"B")))
        for corrupt in [valid[:-1], valid[:-512], valid[:-1]+b"X",
                        valid.replace(b"\x12\x02\x01\x02", b"\x12\x02\x01\x01")]:
            cli("deconstruct", 64, data=corrupt, invalid=True)


if __name__ == "__main__":
    unittest.main()
