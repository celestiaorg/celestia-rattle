"""prove.sh names each foreign function that the node declares, and no other."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def declared():
    for path in sorted((ROOT / "src").glob("*.rt")):
        module = "" if path.stem == "signed" else path.stem + "::"
        for block in re.findall(r'extern "C" \{(.*?)\n\}', path.read_text(), re.S):
            for name in re.findall(r"\bfn (\w+)", block):
                yield module + name


if __name__ == "__main__":
    listed = re.search(r"^foreign=\((.*?)\)", (ROOT / "prove.sh").read_text(), re.S | re.M)
    names = listed[1].split()
    assert sorted(names) == sorted(declared()), set(names) ^ set(declared())
    print(len(names), "foreign functions")
