"""Run new arithmetic inputs through celestia-rs's own conformance evaluator."""

import json
import os
from pathlib import Path
import random
import subprocess
import sys
from sdk_math import check
from protocol import HERE

BINARY = HERE.parent / "target/math_oracle"


def build():
    root = HERE.parent
    ref = Path(os.environ.get("CELESTIA_RS", root.parent / "celestia-rs"))
    target = root / "target"
    libraries, folders = {}, {}
    for line in (target / "artifacts.jsonl").read_text().splitlines():
        artifact = json.loads(line)
        if artifact["reason"] == "compiler-artifact":
            for path in artifact["filenames"]:
                if path.endswith(".rlib"):
                    libraries[artifact["target"]["name"]] = Path(path)
                if path.endswith((".rlib", ".rmeta", ".so")):
                    folders[Path(path).parent] = None
    # Keep the upstream test implementation local to the ignored build directory.
    source = (ref / "crates/tier-0-primitives/math/tests/conformance.rs").read_text()
    src = target / "math_reference.rs"
    src.write_text(
        source.split("#[test]")[0]
        + """
fn main() {
    let vectors: Vec<Vector> = serde_json::from_reader(std::io::stdin()).unwrap();
    for v in vectors { println!("{}", eval(&v).unwrap_or_else(||"error".into())); }
}
"""
    )
    cmd = ["rustc", "--edition=2024", "-Awarnings", str(src), "-o", str(BINARY)]
    for folder in folders:
        cmd.extend(["-L", f"dependency={folder}"])
    for name in ["math", "serde", "serde_json"]:
        cmd.extend(["--extern", f"{name}={libraries[name]}"])
    subprocess.run(
        cmd,
        check=True,
        env=dict(
            os.environ, CARGO_MANIFEST_DIR=str(ref / "crates/tier-0-primitives/math")
        ),
    )

def generate():
    rng = random.Random(7179)

    def value():
        return rng.getrandbits(rng.randrange(257)) * rng.choice([-1, 1])

    def dec(n):
        return ("-" if n < 0 else "") + f"{abs(n) // 10**18}.{abs(n) % 10**18:018}"

    for _ in range(480):
        a, b = value(), value()
        for op in ["add", "sub", "mul", "quo", "mod"]:
            yield "int_" + op, [str(a), str(b)]
        x, y = dec(a * rng.randrange(10**18)), dec(b * rng.randrange(10**18))
        for op in [
            "mul",
            "quo",
            "mul_round_up",
            "quo_round_up",
            "quo_truncate",
            "add",
            "sub",
        ]:
            yield "dec_" + op, [x, y]
        yield "dec_quo_int", [x, str(b)]
        yield "dec_mul_int", [x, str(b)]
    for n in range(-15, 16):
        for sign in [-1, 1]:
            for op in ["dec_quo", "dec_quo_round_up", "dec_mul"]:
                yield op, [dec(n), dec(sign * 2 * 10**18)]


if __name__ == "__main__":
    if sys.argv[1:] == ["--build"]:
        build()
        sys.exit()
    cases = [dict(op=op, args=args, out="") for op, args in generate()]
    results = subprocess.check_output([BINARY], input=json.dumps(cases).encode())
    for case, line in zip(cases, results.decode().splitlines(), strict=True):
        case["out"] = line
    check(cases)
