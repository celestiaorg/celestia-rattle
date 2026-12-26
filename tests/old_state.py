"""Kill the application at random moments of a chain that goes from app version 1 to 5.

It must continue from its database with the app hashes of Go, also at the
upgrades that add and remove stores.
"""
import random
import subprocess
import sys
import tempfile
import time

from go_replay import HERE, Recording, fields, finalize, msg, number, one, uint

CHAIN = "v1-v3+v4-to-v5"


class Application:
    def __init__(self, home, second):
        # Small logs make the short chain cross many checkpoints.
        self.process = subprocess.Popen(
            [HERE.parent / "target/celestia-signed", "abci-signed-snapshots", "test",
             f"--state={home}", "--state-log-bytes=20000", f"--v2-upgrade-height={second}"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def send(self, request):
        self.process.stdin.write(uint(len(request)) + request)
        self.process.stdin.flush()

    def receive(self, tag):
        size = b""
        while not size or size[-1] >= 128:
            byte = self.process.stdout.read(1)
            assert byte, "the application stopped"
            size += byte
        reply = fields(self.process.stdout.read(number(size, 0)[0]))
        assert tag in reply, reply
        return fields(one(reply, tag))

    def kill(self):
        self.process.kill()
        self.process.communicate()


def main():
    chain = Recording(CHAIN)
    last, height = max(chain.results), 0
    rng = random.Random(1)
    starts = 0
    with tempfile.TemporaryDirectory() as home:
        while height < last:
            app = Application(home, chain.second)
            starts += 1
            app.send(msg(3, b""))
            info = app.receive(4)
            found = one(info, 4, 0)
            assert found in (height, height + 1), (found, height)
            height = found
            if height == 0:
                app.send(one(fields(chain.init_chain()), 3))
                app.receive(6)
            else:
                assert one(info, 5).hex().upper() == chain.roots[height]["app_hash"], height
            for _ in range(rng.randrange(3)):
                if height == last:
                    break
                height += 1
                app.send(finalize(chain.blocks[height], chain.signers[height - 1]))
                got = one(app.receive(21), 5).hex().upper()
                assert got == chain.roots[height]["app_hash"], height
                app.send(msg(11, b""))
                app.receive(12)
            if height < last:
                # No answer says if this block is durable.
                app.send(finalize(chain.blocks[height + 1], chain.signers[height]))
                app.send(msg(11, b""))
                time.sleep(rng.random() * 0.05)
            app.kill()
    print(f"{last} blocks matched Go over {starts} starts")


if __name__ == "__main__":
    sys.exit(main())
