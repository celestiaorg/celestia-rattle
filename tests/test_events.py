"""Compare successful message data and events with celestia-rs run_msgs."""
from test_unbond import genesis, withdraw
from test_delegate import delegate, batch
from test_bank import A,B,send,block,run
from protocol import msg, frame, frames, fields, HERE
import subprocess


def scenario():
    return [genesis(),block(1,batch(7,send(A,B,5000000),delegate(A,1234567))),msg(11),
            block(2,batch(8,withdraw(A,333333)),batch(0,delegate(B,1000000))),msg(11),
            block(3,batch(9,withdraw(A,12345),send(A,B,10**15))),msg(11)]


def results(items):
    rust=subprocess.check_output([HERE.parent/"target/bank_oracle","--events"],input=b"".join(map(frame,items)))
    actual=[v for k,b in run(items) if k==21 for tag,v in fields(b) if tag==2]
    return list(frames(rust)),actual


if __name__=="__main__":
    expected,actual=results(scenario())
    assert len(actual)==len(expected)==4
    for want,got in zip(expected,actual):
        assert list(fields(want))==[(k,v) for k,v in fields(got) if k in (2,7)],(want,got)
    print("Matched TxMsgData and indexed handler events for four Rust router results")
