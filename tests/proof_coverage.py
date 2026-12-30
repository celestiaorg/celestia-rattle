#!/usr/bin/env python3
"""Print how much of src/ has a proof of behaviour.

A function counts as proved when it is marked #[total] in a module that
`prove.sh core` checks: it never panics and it always returns. The second
line counts those that also have an `ensures`, which says what the result is.
Test modules are not counted. With --min N, exit with 1 when the percentage
of proved functions is below N, or when a module with proofs is missing in
one of the executables: the specs name its types, so the proof of that
executable would fail.
"""
import glob
import re
import sys

FUNCTION = re.compile(
    r"^\s*(?:pub(?:\([a-z]+\))? )?(?:const |async |unsafe |safe )*fn \w+", re.M
)


def code(path):
    text = open(path).read()
    end = text.find("#[cfg(test)]")
    return text if end < 0 else text[:end]


def contracts(text):
    """Count the #[total] functions that have an `ensures`."""
    count = 0
    for part in text.split("#[total]")[1:]:
        starts = [found.start() for found in FUNCTION.finditer(part)]
        own = part[: starts[1]] if len(starts) > 1 else part
        count += bool(re.search(r"^\s*ensures\b", own, re.M))
    return count


def lines(text):
    return sum(1 for row in text.splitlines() if row.strip() and not row.strip().startswith("//"))


def main():
    names = re.search(r"cp src/\{([^}]*)\}\.rt", open("prove.sh").read()).group(1)
    checked = {f"src/{name}.rt" for name in names.split(",")}
    functions = proved = stated = limited = all_lines = proved_lines = 0
    rows = []
    for path in sorted(glob.glob("src/**/*.rt", recursive=True)):
        text = code(path)
        count = len(FUNCTION.findall(text))
        total = text.count("#[total]") if path in checked else 0
        functions += count
        proved += min(total, count)
        all_lines += lines(text)
        stated += contracts(text) if path in checked else 0
        if path in checked:
            proved_lines += lines(text)
            limited += len(re.findall(r"^\s*total_if\b", text, re.M))
        rows.append((count - min(total, count), path, count))
    percent = 100 * proved / functions
    if "--files" in sys.argv:
        for missing, path, count in sorted(rows, reverse=True):
            if missing:
                print(f"{missing:5} of {count:5} functions without a proof  {path}")
    print(f"functions proved to return without a panic: {proved} of {functions} ({percent:.2f}%)")
    print(
        f"of these, with a contract for the result: {stated} of {functions} "
        f"({100 * stated / functions:.2f}%)"
    )
    print(f"not counted above, proved to return under a condition (total_if): {limited}")
    print(
        f"lines in modules that the prover checks: {proved_lines} of {all_lines} "
        f"({100 * proved_lines / all_lines:.2f}%)"
    )
    if "--min" in sys.argv:
        for root in ("src/main.rt", "src/signed.rt"):
            modules = set(re.findall(r"^(?:pub )?mod (\w+);", open(root).read(), re.M))
            absent = sorted(name for name in names.split(",") if name not in modules)
            if absent:
                print(f"{root} has no line `mod x;` for: {', '.join(absent)}")
                return 1
        return percent < float(sys.argv[sys.argv.index("--min") + 1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
