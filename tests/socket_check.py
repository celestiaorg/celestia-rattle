"""Exercise simultaneous ABCI roles against the local Rattle simulator."""
import socket
import subprocess
from contextlib import ExitStack
import select
from test import BIN
from test_bank import genesis, block, query, balance, tx, send, A, B
from protocol import frame,msg,fields,read_bytes


def request(conn, req):
    conn.sendall(frame(req))
    def octets():
        while True:
            b = conn.recv(1)
            if not b:
                raise EOFError("peer closed")
            yield b[0]
    return next(fields(read_bytes(octets())))


def check():
    with ExitStack() as stack:
        process = stack.enter_context(subprocess.Popen([BIN,"abci-sim-tcp","0"],stdout=subprocess.PIPE))
        stack.callback(process.terminate)
        assert select.select([process.stdout],[],[],5)[0]
        address = process.stdout.readline().decode().strip()
        assert address.startswith("127.0.0.1:"),address
        def connect():
            return stack.enter_context(socket.create_connection(("127.0.0.1",int(address.split(":")[1])),timeout=5))
        slow, consensus, reader = connect(),connect(),connect()
        slow.sendall(b"\x81")
        assert request(consensus,genesis(100))[0]==6
        first=block(1,tx(send(A,B,21)))
        assert request(consensus,first)[0]==21
        assert 4 not in dict(fields(request(reader,msg(3))[1]))
        assert request(consensus,msg(11))==(12,b"")
        assert balance(request(reader,query(B))[1])==21
        # An invalid length affects only its own connection.
        slow.sendall(b"\xff"*10)
        try:
            assert slow.recv(1)==b""
        except ConnectionResetError:
            pass
        assert request(reader,msg(2))==(3,b"")
        assert request(connect(),msg(1,msg(1,b"ready")))==(2,msg(1,b"ready"))
        print("Matched multi-connection commit visibility, framing and reconnect")


if __name__=="__main__":
    check()
