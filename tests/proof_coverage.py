#!/usr/bin/env python3
"""Print how much of src/ has a proof of behaviour.

A function counts as proved when it is marked #[total] in a module that
`prove.sh core` checks. Test modules are not counted. With --min N, exit
with 1 when the percentage of proved functions is below N.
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


def lines(text):
    return sum(1 for row in text.splitlines() if row.strip() and not row.strip().startswith("//"))


def main():
    names = re.search(r"cp src/\{([^}]*)\}\.rt", open("prove.sh").read()).group(1)
    checked = {f"src/{name}.rt" for name in names.split(",")}
    functions = proved = all_lines = proved_lines = 0
    rows = []
    for path in sorted(glob.glob("src/**/*.rt", recursive=True)):
        text = code(path)
        count = len(FUNCTION.findall(text))
        total = text.count("#[total]") if path in checked else 0
        functions += count
        proved += min(total, count)
        all_lines += lines(text)
        if path in checked:
            proved_lines += lines(text)
        rows.append((count - min(total, count), path, count))
    percent = 100 * proved / functions
    if "--files" in sys.argv:
        for missing, path, count in sorted(rows, reverse=True):
            if missing:
                print(f"{missing:5} of {count:5} functions without a proof  {path}")
    print(f"functions with a proof of behaviour: {proved} of {functions} ({percent:.2f}%)")
    print(
        f"lines in modules that the prover checks: {proved_lines} of {all_lines} "
        f"({100 * proved_lines / all_lines:.2f}%)"
    )
    if "--min" in sys.argv:
        return percent < float(sys.argv[sys.argv.index("--min") + 1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
