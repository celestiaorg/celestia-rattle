"""Account indexes and trusted sequence checking, without signature verification."""
import json
import subprocess
import unittest
from protocol import msg, num, fields, frame, HERE
from test_bank import genesis, block, send, tx, run, query, balance, A, B


def initial():
    data = dict(fields(dict(fields(genesis()))[5]))
    app = json.loads(data[5])
    app["auth"] = {"params":{"max_memo_characters":"256","tx_sig_limit":"7",
                             "tx_size_cost_per_byte":"10","sig_verify_cost_ed25519":"590",
                             "sig_verify_cost_secp256k1":"1000"},
                   "accounts":[{"@type":"/cosmos.auth.v1beta1.BaseAccount",
                                "address":A.decode(),"pub_key":None,"account_number":"0",
                                "sequence":"7"}]}
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def payment(a,b,n,sequence):
    return tx(send(a,b,n))+msg(2,msg(1,num(3,sequence)))


class Account(unittest.TestCase):
    def test_check_state(self):
        addr=bytes.fromhex("84ebd1bdf6aae651dcea9ccc60487daae83e87cd")
        seq=msg(21,msg(1,addr))
        first=payment(A,B,10,7)
        check=msg(8,msg(1,first))
        replies=run([initial(),seq,check,seq,check,block(1,first),msg(11),seq,
                     block(2,payment(A,B,10**15,8)),msg(11),seq,query(B)])
        self.assertEqual([k for k,v in replies],[6,22,9,22,9,21,12,22,21,12,22,7])
        self.assertEqual([dict(fields(v)).get(1,0) for k,v in replies if k==9],[0,32])
        self.assertEqual([dict(fields(v)).get(1,0) for k,v in replies if k==22],[7,8,8,9])
        self.assertEqual(balance(replies[-1][1]),10)


def differential():
    items=[initial()]
    for h in range(1,51):
        a=7+2*(h-1)
        items.extend([block(h,payment(A,B,h*13,a),payment(B,A,h,h-1),
                            payment(A,B,10**15,a+1),payment(A,B,5,a+1)),msg(11)])
    rust=subprocess.check_output([HERE.parent/"target/bank_oracle"],input=b"".join(frame(x) for x in items))
    actual=[dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(rust)==32*50 and len(actual)==50
    for i,root in enumerate(actual):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())
    print("Matched 50 independent auth, bank and mint commitments")


if __name__=="__main__":
    differential()
