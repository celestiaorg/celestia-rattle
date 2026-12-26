"""Random staking histories with slashing, compared with the outcomes of Go.

Validators miss votes, sign twice, lose all their stake and gain it again. Run
with a first seed and a number of seeds, and GO_ORACLES, to try new histories.
A third argument, polls, adds proposals that change the slashing parameters.
Without arguments, this replays the recorded ones.
"""

import json
import os
import random
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

from commit_vectors import exe
from cryptography.hazmat.primitives.asymmetric import ec
from go_vectors import RECORDS
from message_fuzz import GOV
from protocol import fields, frame, msg, num, read_bytes
from signed_check import address, sign
from signed_redelegation import history
from signed_rewards import operator
from signed_spend import any_msg

STAKE = b"/cosmos.staking.v1beta1.Msg"
VOTE = b"/cosmos.gov.v1.Msg"
DIST = b"/cosmos.distribution.v1beta1.Msg"
KEYS = [ec.derive_private_key(5000 + i, ec.SECP256K1()) for i in range(7)]
USERS = [address(k) for k in KEYS]
FRACTIONS = ["0.0", "0.01", "0.02", "0.333333333333333333", "0.5", "0.999999", "1.0"]
SMALL = [1, 2, 3, 7, 99, 1000]


class Node:
    def __init__(self, command):
        pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.process = subprocess.Popen(command, stderr=subprocess.DEVNULL, **pipes)

    def __call__(self, request):
        self.process.stdin.write(frame(request))
        self.process.stdin.flush()
        src = iter(lambda: self.process.stdout.read(1)[0], None)
        return next(fields(read_bytes(src)))

    def close(self):
        self.process.stdin.close()
        self.process.stdout.close()
        self.process.wait()


def coin(n):
    return msg(1, b"utia") + msg(2, b"%d" % n)


class History:
    def __init__(self, seed, version, node, polls=False):
        self.random = random.Random(seed)
        self.polls, self.proposals = polls, 0
        self.version, self.node = version, node
        self.sequences = [0] * len(KEYS)
        self.time = 1791955000
        self.sets = [{}, {}, {}]
        self.past = {}
        self.rows, self.requests = [], sha256()
        self.unbonding = []
        self.start()

    def call(self, request):
        self.requests.update(frame(request))
        return self.node(request)

    def start(self):
        pick = self.random.choice
        records = history("v9-empty" if self.version == 9 else "empty")
        init = dict(fields(next(fields(records[0]))[1]))
        self.header = dict(fields(next(fields(records[1]))[1]))
        self.chain = init[2]
        g = json.loads(init[5])
        for i, user in enumerate(USERS, 2):
            entry = dict(g["auth"]["accounts"][0], address=user.decode(), pub_key=None)
            entry.update(account_number=str(i), sequence="0")
            g["auth"]["accounts"].append(entry)
            coins = [dict(denom="utia", amount=str(10**12))]
            g["bank"]["balances"].append(dict(address=user.decode(), coins=coins))
        total = sum(int(b["coins"][0]["amount"]) for b in g["bank"]["balances"])
        g["bank"]["supply"][0]["amount"] = str(total)
        self.unbonding_time = pick([1, 20, 60])
        g["staking"]["params"].update(
            unbonding_time=f"{self.unbonding_time}s",
            max_validators=pick([2, 3, 100]),
            max_entries=pick([2, 7]),
        )
        g["slashing"]["params"].update(
            signed_blocks_window=str(pick([3, 5, 8])),
            min_signed_per_window=pick(["0.5", "0.334", "1.0"]),
            downtime_jail_duration=pick(["1s", "20s"]),
            slash_fraction_double_sign=pick(FRACTIONS),
            slash_fraction_downtime=pick(FRACTIONS),
        )
        if self.polls:
            g["gov"]["params"].update(
                min_deposit=[dict(denom="utia", amount="1000")],
                expedited_min_deposit=[dict(denom="utia", amount="2000")],
                max_deposit_period="30s",
                voting_period=pick(["6s", "20s", "60s"]),
                expedited_voting_period="1s",
                quorum=pick(["0.1", "0.000001", "0.000001"]),
                burn_vote_quorum=pick([True, False]),
            )
        stake = g["genutil"]["gen_txs"][0]["body"]["messages"][0]
        self.main = stake["validator_address"].encode()
        self.operators = [self.main, *map(operator, USERS[:3])]
        params = b"".join(msg(k, v) for k, v in fields(init[3]) if k != 4)
        first = msg(1, num(1, self.time)) + msg(2, init[2])
        first += msg(3, params + msg(4, num(1, self.version)))
        kind, reply = self.call(
            msg(5, first + msg(5, json.dumps(g).encode()) + num(6, 1))
        )
        assert kind == 6, reply
        self.update(reply, 2)

    def update(self, reply, tag):
        """Apply validator updates to the set two blocks later."""
        current = dict(self.sets[-1])
        for k, raw in fields(reply):
            if k == tag:
                change = dict(fields(raw))
                key = dict(fields(change[1]))[1]
                current[sha256(key).digest()[:20]] = change.get(2, 0)
        self.sets.append({k: v for k, v in current.items() if v})
        if tag == 2 and len(self.sets) == 4:
            self.sets = [self.sets[-1]] * 3

    def amount(self):
        r = self.random
        whole = 10**6
        return r.choice([*SMALL, whole - 1, whole, whole + 1, r.randrange(1, 10**10)])

    def create(self, i):
        r = self.random
        # A new key replaces the one of a removed validator.
        key = bytes([i, r.randrange(3)]) + bytes(30)
        rate = r.choice([10, 20, 100])
        rates = b"".join(
            msg(n, b"%d" % (x * 10**16)) for n, x in ((1, rate), (2, 100), (3, 1))
        )
        body = msg(1, msg(1, b"n")) + msg(2, rates)
        body += msg(3, b"%d" % r.choice([1, 1, 1000, 10**6])) + msg(
            5, operator(USERS[i])
        )
        body += msg(6, any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, key)))
        return any_msg(STAKE + b"CreateValidator", body + msg(7, coin(self.amount())))

    def poll(self, i):
        """Submit a change of the slashing parameters, or fund or vote on one."""
        r, user = self.random, USERS[i]
        ident = num(1, r.randint(max(1, self.proposals - 2), max(1, self.proposals)))
        kind = r.randrange(10)
        if kind < 2 or not self.proposals:
            fraction = lambda: b"%d" % int(float(r.choice(FRACTIONS)) * 10**18)
            window = num(1, r.choice([2, 4, 9])) + msg(2, b"%d" % (5 * 10**17))
            values = window + msg(3, num(1, r.choice([1, 9])))
            values += msg(4, fraction()) + msg(5, fraction())
            change = any_msg(
                b"/cosmos.slashing.v1beta1.MsgUpdateParams",
                msg(1, GOV) + msg(2, values),
            )
            deposit = msg(2, coin(r.choice([999, 1000, 2000, 2000, 5000])))
            text = msg(4, b"m") + msg(5, b"t") + msg(6, b"s")
            body = msg(1, change) + deposit + msg(3, user) + text
            return any_msg(VOTE + b"SubmitProposal", body + num(7, r.randrange(2)))
        if kind == 2:
            body = ident + msg(2, user) + msg(3, coin(r.choice([1, 1000])))
            return any_msg(VOTE + b"Deposit", body)
        if kind < 8:
            choice = r.choice([1] * 9 + [2, 3, 4])
            return any_msg(VOTE + b"Vote", ident + msg(2, user) + num(3, choice))
        parts = r.choice([[1], [5, 5], [3, 7], [1, 2, 7], [1, 2, 3, 4]])
        options = b"".join(
            msg(
                3,
                num(1, n) + msg(2, b"0.%d" % x if x < 10 and len(parts) > 1 else b"1"),
            )
            for n, x in enumerate(parts, 1)
        )
        return any_msg(VOTE + b"VoteWeighted", ident + msg(2, user) + options)

    def message(self, i):
        r = self.random
        if self.polls and r.random() < 0.6:
            return self.poll(i)
        user, op = USERS[i], r.choice(self.operators)
        if i < 3 and r.random() < 0.6:
            op = self.operators[i + 1]
        pair = msg(1, user) + msg(2, op)
        kind = r.randrange(16)
        if i < 3 and kind < 2:
            return self.create(i)
        if kind < 5:
            return any_msg(STAKE + b"Delegate", pair + msg(3, coin(self.amount())))
        if kind < 9:
            self.unbonding.append((i, op, self.height))
            return any_msg(
                STAKE + b"Undelegate", pair + msg(3, coin(self.stake(i, op)))
            )
        if kind < 11:
            to = msg(3, r.choice(self.operators)) + msg(4, coin(self.stake(i, op)))
            return any_msg(STAKE + b"BeginRedelegate", pair + to)
        if kind == 11 and self.unbonding:
            _, op, height = r.choice(self.unbonding)
            body = msg(1, user) + msg(2, op) + msg(3, coin(self.stake(i, op)))
            return any_msg(STAKE + b"CancelUnbondingDelegation", body + num(4, height))
        if kind == 12:
            return any_msg(DIST + b"WithdrawDelegatorReward", pair)
        if kind == 13 and i < 3:
            return any_msg(
                DIST + b"WithdrawValidatorCommission", msg(1, operator(user))
            )
        if kind == 14:
            return any_msg(
                DIST + b"DepositValidatorRewardsPool",
                pair + msg(3, coin(self.amount())),
            )
        return any_msg(b"/cosmos.slashing.v1beta1.MsgUnjail", msg(1, operator(user)))

    def stake(self, i, op):
        """Choose all of a delegation, or another amount."""
        if self.random.random() < 0.6:
            pair = msg(1, USERS[i]) + msg(2, op)
            path = b"/cosmos.staking.v1beta1.Query/Delegation"
            _, reply = self.node(
                msg(6, msg(1, pair) + msg(2, path) + num(3, self.height - 1))
            )
            found = dict(fields(reply)).get(7)
            if found:
                held = dict(fields(dict(fields(dict(fields(found))[1])).get(2, b"")))
                n = int(held.get(2, b"0"))
                return max(1, n - self.random.choice([0, 0, 0, 1, 2]))
        return self.amount()

    def transaction(self, i, *items):
        items = items or [
            self.message(i) for _ in range(self.random.choice([1, 1, 2, 3]))
        ]
        tx = sign(
            KEYS[i],
            USERS[i],
            seq=self.sequences[i],
            account=2 + i,
            chain=self.chain,
            messages=items,
            gas=3000000,
            fee_amount=20000,
        )
        self.sequences[i] += 1
        return tx

    def evidence(self, height):
        r = self.random
        signers = [(h, a) for h in self.past if h < height for a in self.past[h]]
        if not signers or r.random() > 0.15:
            return b""
        past, addr = r.choice(signers)
        power = self.past[past][addr]
        value = num(1, r.choice([1, 2])) + msg(2, msg(1, addr) + num(3, power))
        stamp = self.times[past]
        value += (
            num(3, past) + msg(4, num(1, stamp)) + num(5, sum(self.past[past].values()))
        )
        return msg(3, value)

    def run(self, blocks):
        r = self.random
        self.times = {}
        for height in range(1, blocks + 1):
            self.height = height
            self.time += r.choice([1, 1, 5, 25])
            votes = b""
            if height > 1:
                for addr, power in sorted(self.past[height - 1].items()):
                    flag = 1 if r.random() < 0.35 else 2
                    votes += msg(2, msg(1, msg(1, addr) + num(3, power)) + num(3, flag))
            txs = b""
            if height == 2:
                for i in range(3):
                    txs += msg(1, self.transaction(i, self.create(i)))
            elif height > 2:
                for _ in range(r.randrange(6)):
                    txs += msg(1, self.transaction(r.randrange(len(KEYS))))
            signers = self.sets[height - 1] if height < 3 else self.sets[height]
            self.past[height], self.times[height] = signers, self.time
            stamp = num(1, self.time)
            old = dict(fields(self.header[20]))
            old.update({3: height, 4: stamp})
            header = b"".join(
                num(k, v) if isinstance(v, int) else msg(k, v)
                for k, v in sorted(old.items())
            )
            proposer = min(signers) if signers else self.header[8]
            body = txs + msg(2, votes) + self.evidence(height) + msg(4, self.header[4])
            body += num(5, height) + msg(6, stamp) + msg(7, self.header[7])
            kind, reply = self.call(msg(20, body + msg(8, proposer) + msg(20, header)))
            if kind != 21:
                self.rows.append(["exception"])
                return
            codes = []
            events = sha256()
            for k, raw in fields(reply):
                if k == 2:
                    d = dict(fields(raw))
                    codes.append([d.get(1, 0), d.get(6, 0)])
                    found = (
                        n == 7 and b"voting_period_start" in v for n, v in fields(raw)
                    )
                    self.proposals += sum(found)
                events.update(num(k, 1) + (raw if isinstance(raw, bytes) else b""))
            row = dict(fields(reply))
            self.rows.append([codes, row[5].hex()[:16], events.hexdigest()[:8]])
            self.update(reply, 3)
            kind, _ = self.call(msg(11))
            assert kind == 12


def play(command, seed, version, blocks, polls=False):
    node = Node(command)
    try:
        h = History(seed, version, node, polls)
        h.run(blocks)
    finally:
        node.close()
    return [h.requests.hexdigest(), *h.rows]


def go(version):
    return [Path(os.environ["GO_ORACLES"]) / f"go-v{version}"]


def compare(want, got, label):
    for i, (x, y) in enumerate(zip(want[1:], got[1:]), 1):
        assert x == y, f"{label} block {i}\n{x}\n{y}"
    assert want == got, label


def replay(name, seeds, polls=False):
    path = RECORDS / f"{name}.json"
    if "GO_ORACLES" in os.environ:
        plays = (play(go(9 + s % 3), s, 9 + s % 3, 50, polls) for s in seeds)
        path.write_text("[\n" + ",\n".join(map(json.dumps, plays)) + "\n]\n")
    for seed, want in zip(seeds, json.loads(path.read_text()), strict=True):
        compare(want, play(PORT, seed, 9 + seed % 3, 50, polls), f"seed {seed}")
        print(f"seed {seed}: {sum(len(r[0]) for r in want[1:])} transactions")


PORT = [os.getenv("PORT", exe), "abci-signed"]

if __name__ == "__main__":
    if len(sys.argv) > 1:
        first, count = map(int, sys.argv[1:3])
        polls = sys.argv[3:] == ["polls"]
        for seed in range(first, first + count):
            version = 9 + seed % 3
            want = play(go(version), seed, version, 60, polls)
            got = play(PORT, seed, version, 60, polls)
            try:
                compare(want, got, f"seed {seed} v{version}")
            except AssertionError as e:
                print("DIFF", str(e)[:1500], flush=True)
        sys.exit()
    # Most of these once found a difference.
    replay("stake-fuzz", [2, 5, 7, 8, 9, 11, 12, 49, 55, 62, 93, 105])
    replay("stake-votes", range(6), polls=True)
