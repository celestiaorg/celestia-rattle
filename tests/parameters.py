"""Differential tests of consensus parameter validation, updates and activation."""
from commit_vectors import corpus,run
from protocol import msg,num

v=corpus("ctypes/params")
cases=v["cases"]
updates=v["updates"]
activation=v["vote_extensions"]


def update(c):
    return msg(1,bytes.fromhex(c["base"]))+msg(2,bytes.fromhex(c["update"]))+num(3,c["height"])


def enabled(c):
    return num(3,c["height"]%2**64)+num(4,c["enable"]%2**64)


for c,r in run("parameters",cases,lambda c:msg(1,bytes.fromhex(c["proto"]))):
    assert r[1].hex()==c["hash"]
    assert r[2].decode()==c["validate_err"],(r[2],c["validate_err"])
for c,r in run("parameters",updates,update):
    assert r[1].hex()==c["result"],(r[1].hex(),c["result"])
    assert r[2].decode()==c["validate_update_err"],(r[2],c["validate_update_err"])
for c,r in run("parameters",activation,enabled):
    assert r[1].decode()==c["result"]
print(len(cases),"parameter sets,",len(updates),"updates and",len(activation),"activation cases matched")
