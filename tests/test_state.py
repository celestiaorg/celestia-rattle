"""IAVL and multistore commitments compared to celestia-rs fixtures."""
import json
import unittest
from test import cli, fixture, frame


def uint(n):
    b = bytearray()
    while n >= 128:
        b.append((n & 127) | 128)
        n >>= 7
    return bytes(b + bytes([n]))


def mount(names):
    return uint(len(names)) + b"".join(frame(n.encode()) for n in names)


def batch(version, writes):
    data = bytearray(uint(version) + uint(len(writes)))
    for store, key, value in writes:
        data += uint(store) + frame(key)
        data += b"\0" if value is None else b"\1"+frame(value)
    return data


def snapshot(path):
    state = json.loads(path.read_bytes())
    stores = sorted(state["stores"], key=lambda s: s["name"])
    writes = [(i, bytes.fromhex(k), bytes.fromhex(v)) for i,s in enumerate(stores)
              for k,v in (s.get("kv", []))]
    data = mount([s["name"] for s in stores]) + batch(1, writes)
    roots = cli("state", data=data)
    for i, store in enumerate(stores):
        if roots[i*32:i*32+32].hex() != store["hash"]:
            raise AssertionError((path, store["name"], roots[i*32:i*32+32].hex(), store["hash"]))
    if roots[-32:].hex() != state["app_hash"]:
        raise AssertionError(path)


class State(unittest.TestCase):
    def test_root_history(self):
        for kind in ("iavl", "multistore"):
            for case in fixture(kind)["cases"]:
                with self.subTest(case=case["label"]):
                    names = sorted(case.get("mounts", ["default"]))
                    data = mount(names)
                    expected = []
                    for c in case["commits"]:
                        writes = [(names.index(w.get("store_name", "default")), bytes.fromhex(w["key_hex"]),
                                   bytes.fromhex(w.get("value_hex", "")) if w["action"] == "set" else None)
                                  for w in c["mutations"]]
                        data += batch(c["version"], writes)
                        if kind == "iavl":
                            expected.extend([c["root_hash_hex"], None])
                        else:
                            expected.extend(s["hash_hex"] for s in c["store_infos"])
                            expected.append(c["app_hash_hex"])
                    roots = cli("state", data=data)
                    self.assertEqual(len(roots), len(expected)*32)
                    for i, root in enumerate(expected):
                        if root:
                            self.assertEqual(roots[32*i:32*i+32].hex(), root)

    def test_reject_bad_history(self):
        for data in (mount(["a","a"]), mount([])+batch(1, [(0,b"a",b"1")]),
                     mount([])+batch(1, [])+batch(3, []), mount(["a"])+batch(1,[(0,b"",b"x")])):
            cli("state", data=data, invalid=True)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    paths = sorted(Path(sys.argv[1]).glob("*/state/1.json"))
    if not paths:
        raise SystemExit("no devnet height-one states found")
    for path in paths:
        snapshot(path)
    print(f"Matched all store roots and app hashes for {len(paths)} devnet snapshots")
