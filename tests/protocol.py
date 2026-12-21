from test import frame, HERE
from test_state import uint
import subprocess


def read_uint(src):
    result = 0
    for shift in range(0, 70, 7):
        b = next(src)
        result |= (b & 127) << shift
        if b < 128:
            return result
    raise ValueError("oversized varint")


def read_bytes(src):
    return bytes(next(src) for _ in range(read_uint(src)))


def frames(raw):
    src = iter(raw)
    while True:
        try:
            yield read_bytes(src)
        except StopIteration:
            return


def msg(tag, data=b""):
    return uint(tag*8+2)+frame(data)


def num(tag, val):
    return uint(tag*8)+uint(val)


def fields(raw):
    src = iter(raw)
    while True:
        try:
            tag = read_uint(src)
        except StopIteration:
            return
        if tag%8 == 2:
            yield tag//8, read_bytes(src)
        elif tag%8 == 0:
            yield tag//8, read_uint(src)
        else:
            raise ValueError(tag)


def oracle(data, recording=False, ibc_fixture=False):
    cmd = [HERE.parent/"target/oracle"]
    if recording:
        cmd.append("--recording")
    if ibc_fixture:
        cmd.append("--ibc-fixture")
    result = subprocess.check_output(cmd, input=data)
    it = frames(result)
    return list(zip(it,it,it))
