import unittest
from protocol import fields, frames, msg, num, frame, oracle
from test import cli


def transcript(items):
    stream = b"".join(frame(request)+frame(delta) for request, delta in items)
    responses = list(frames(cli("abci-replay", data=stream)))
    if len(responses) != len(items):
        raise AssertionError("unpaired reply")
    return [(kind, dict(fields(body))) for kind, body in map(lambda r: next(fields(r)), responses)]


def changes(name, key, value):
    return frame(name)+frame(frame(key)+b"\1"+frame(value))


def differential():
    samples = [(1, msg(1, b"hello")), (2,b""), (3,b""), (5,num(6,2)),
               (6,msg(2,b"/app/version")), (8,b""), (11,b""), (12,b""),
               (13,b""), (14,b""), (15,b""), (16,b""), (17,b""), (21,b"")]
    stream = b"".join(frame(msg(k,v)) for k,v in samples)
    expected = b"".join(frame(reply) for _,reply,_ in oracle(stream))
    if cli("abci", data=stream) != expected:
        raise AssertionError("wire response mismatch")
    print(f"Matched {len(samples)} live reference responses")


class Abci(unittest.TestCase):
    def test_frames(self):
        echo = msg(1,b"x"*500)
        stream = frame(msg(1,echo))+frame(msg(2))
        self.assertEqual(cli("abci",data=stream),frame(msg(2,echo))+frame(msg(3)))
        for bad in [b"\x80",b"\x02x",b"\xff"*10,b"\x81\x80\x80\x40"]:
            cli("abci", data=bad,invalid=True)

    def test_staging_and_history(self):
        query = msg(1,b"k")+msg(2,b"/store/bank/key")
        first = msg(20,num(5,1))
        second = msg(20,num(5,2))
        delta = changes(b"bank",b"k",b"v1")
        replies = transcript([
            (msg(5),b""), (second,delta), (first,delta+b"\x01"), (first,delta),
            (msg(3),b""), (msg(6,query),b""), (first,delta), (msg(11),b""),
            (msg(3),b""), (msg(11),b""), (second,changes(b"bank",b"k",b"v2")),
            (msg(6,query),b""), (msg(11),b""), (msg(6,query),b""),
            (msg(6,query+num(3,1)),b"")])
        self.assertEqual([r[0] for r in replies],[6,1,1,21,4,7,1,12,4,1,21,7,12,7,7])
        self.assertNotIn(4,replies[4][1])
        self.assertNotIn(7,replies[5][1])
        self.assertEqual(replies[8][1][5], replies[3][1][5])
        self.assertEqual(replies[8][1][4], 1)
        self.assertEqual([replies[i][1][7] for i in (11,13,14)],[b"v1",b"v2",b"v1"])

    def test_proposal(self):
        data = num(5,1)+num(9,1)
        digest = cli("hash",data=cli("square"))
        replies = transcript([(msg(16,num(5,1)),b""),
                              (msg(17,data+msg(10,digest)),b""),
                              (msg(17,data+msg(10,b"x"*32)),b"")])
        self.assertEqual(replies,[(17,{2:1,3:digest}),(18,{1:1}),(18,{1:2})])


if __name__ == "__main__":
    differential()
