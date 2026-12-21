import subprocess
import tempfile
import unittest
from pathlib import Path

from protocol import frame, frames, fields, msg
from test import BIN, cli
from test_bank import A, B, block, query, balance
from test_auth import initial, payment


class Journal(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"chain"

    def session(self, *items):
        raw = cli("abci-sim", self.path, data=b"".join(frame(x) for x in items))
        return [next(fields(r)) for r in frames(raw)]

    def test_restart(self):
        first = block(1,payment(A,B,31,7))
        second = block(2,payment(A,B,11,8))
        a = self.session(initial(),first,msg(11),second)
        self.assertEqual([k for k,v in a], [6,21,12,21])
        info, read, retry, commit = self.session(msg(3),query(B),second,msg(11))
        self.assertEqual(dict(fields(info[1]))[4],1)
        self.assertEqual(balance(read[1]),31)
        self.assertEqual(retry,a[-1])
        self.assertEqual(commit,(12,b""))
        old, current, info = self.session(query(B,1),query(B),msg(3))
        self.assertEqual(balance(old[1]),31)
        self.assertEqual(balance(current[1]),42)
        self.assertEqual(dict(fields(info[1]))[5],dict(fields(retry[1]))[5])

    def test_unbonding_restart(self):
        from test_unbond import genesis, WAITING, batch, withdraw
        first=block(1,batch(7,withdraw(A,321)))
        self.session(genesis(),first,msg(11),block(2),msg(11))
        replies=self.session(query(WAITING),block(3),msg(11),block(4),msg(11),query(WAITING))
        self.assertEqual([balance(v) for k,v in replies if k==7],[321,0])
        final=self.session(block(5),msg(11),query(A))
        self.assertEqual(balance(final[-1][1]),10**12-3+321)

    def test_corruption(self):
        self.session(initial(),block(1),msg(11))
        raw=self.path.read_bytes()
        for damaged in [b"unrelated file",raw[:-1],raw[:-1]+bytes([raw[-1]^1])]:
            self.path.write_bytes(damaged)
            cli("abci-sim",self.path,data=frame(msg(3)),invalid=True)
            self.assertEqual(damaged,self.path.read_bytes())

    def test_exclusive_session(self):
        with subprocess.Popen([BIN,"abci-sim",self.path],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
            p.stdin.write(frame(msg(2)))
            p.stdin.flush()
            self.assertEqual(p.stdout.read(3),frame(msg(3)))
            cli("abci-sim",self.path,data=frame(msg(3)),invalid=True)
            p.stdin.close()
            self.assertEqual(p.wait(timeout=5),0)
