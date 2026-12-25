"""Build squares wider than 128 shares and compare them with Go.

celestia-app v11.0.3 computed the expected values with go-square's builder and
pkg/da for the same transactions.
"""

from hashlib import sha256
from subprocess import run

EXECUTABLE = "./celestia"
# Limit, fill in percent, SHA-256 of the transactions that fit, data root.
EXPECTED = [
    (64, 130, "d023bb1d34c84b133074052916f80b7691cfdc655598fe8c8cc70f85e5d70c61",
     "dac70f519137655be623a2f2fe4f3695c8ea853ce9eeb946f15457831e05f013"),
    (128, 60, "8460ded792ff713336500eb97ea923b9e9201629bc7fec7ec595b2eb58d64053",
     "46ceb9145325f6b62195877730e6371fd9624e235485fae3d7e69d4d14392822"),
    (128, 130, "b304d0d554ba6d63607d9befbe3ef08fbaaacd7b65b0b8be151e79652ffba133",
     "68a3d6f8bc80c7b45865fdbe4e23635fa21969ad7bd84eb700cb31ba3f3bc7df"),
    (256, 60, "796eeb369d64f4824028523ed4a072cf1ef58c49b3d308cedfae80f61e8dc8bc",
     "49fb96fe6a68bd8be455c528e6f1c697238cc423161d7fa8b73028d251a95210"),
    (256, 100, "8e8a612547d3da7bb1603863fc84f28fff6585f1d169f39058786bad44692247",
     "3fec2b55dbb43361e73df86dc71d4b549256949b4bc32dcb93474807536e2101"),
    (256, 130, "7b268857117a40fea2a989585d68c76503653e873f9ab2483ff543d178e03557",
     "fd408e53540912b1c04ada962da8cf560fd58a6343cfe9d6170ef4f38aba2768"),
    (512, 60, "7d948a72fe8650da2baa97ecef47d624dcfbc895cdddda7e35dacfae94e86016",
     "561a897ccec38c1823c124267e64d828f0a8a196909b984a762ca9c1cf524c92"),
]


def varint(n):
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def field(tag, data):
    return varint(tag << 3 | 2) + varint(len(data)) + data


class Generator:
    def __init__(self, seed):
        self.state = seed

    def number(self, limit):
        self.state = (self.state * 1103515245 + 12345) % 2**31
        return (self.state >> 8) % limit

    def data(self, size):
        seed = self.number(1 << 20).to_bytes(4, "big")
        return (sha256(seed).digest() * (size // 32 + 1))[:size]


def transactions(limit, fill):
    random = Generator(limit + fill)
    out = [b"\x0a" + random.data(200 + random.number(400)) for _ in range(300)]
    size, target = 0, limit * limit * 478 * fill // 100
    while size < target:
        blobs = b""
        for _ in range(1 + random.number(3)):
            data = random.data(1 + random.number(1 << (6 + random.number(15))))
            blobs += field(2, field(1, bytes(18) + random.data(10)) + field(2, data))
            size += len(data)
        out.append(field(1, random.data(300)) + blobs + field(3, b"BLOB"))
    return out


def framed(items):
    return b"".join(varint(len(item)) + item for item in items)


def merkle(items):
    if len(items) == 1:
        return sha256(b"\0" + items[0]).digest()
    half = 1
    while half * 2 < len(items):
        half *= 2
    return sha256(b"\1" + merkle(items[:half]) + merkle(items[half:])).digest()


def call(data, *args):
    return run([EXECUTABLE, *args], input=data, capture_output=True, check=True).stdout


def square(limit, fill):
    kept = call(framed(transactions(limit, fill)), "included", str(limit), "64")
    header = call(call(kept, "construct", str(limit), "64"), "dah")
    roots = [header[i + 2:i + 92] for i in range(0, len(header), 92)]
    return sha256(kept).hexdigest(), merkle(roots).hex()


if __name__ == "__main__":
    for limit, fill, kept, root in EXPECTED:
        assert square(limit, fill) == (kept, root), (limit, fill)
    print(len(EXPECTED), "squares matched Go up to a limit of", EXPECTED[-1][0], "shares")
