"""Join coverage files and print the lines that no program ran.

Usage: coverage_report.py FILE... for the table of all modules, or
coverage_report.py --lines MODULE FILE... for the line numbers of one.
"""

import sys
from collections import defaultdict


def load(paths):
    """Return the runs of each line. A line can be in several programs."""
    modules = defaultdict(dict)
    for path in paths:
        name = None
        with open(path) as file:
            for row in file:
                if row.startswith("SF:"):
                    name = row.strip().rsplit("/", 1)[-1].removesuffix(".rs")
                elif row.startswith("DA:"):
                    line, runs = map(int, row[3:].split(",")[:2])
                    modules[name][line] = max(modules[name].get(line, 0), runs)
    return modules


def report(modules):
    missed = {name: sum(not n for n in lines.values()) for name, lines in modules.items()}
    for name in sorted(modules, key=missed.get, reverse=True):
        total = len(modules[name])
        yield f"{missed[name]:6} of {total:6}  {100 * (1 - missed[name] / total):5.1f}%  {name}"
    total = sum(map(len, modules.values()))
    missing = sum(missed.values())
    yield f"{missing:6} of {total:6}  {100 * (1 - missing / total):5.2f}%  all lines"


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--lines"]:
        print(*sorted(n for n, runs in load(args[2:])[args[1]].items() if not runs))
    elif args:
        print("missed lines, share of lines that ran, module")
        print(*report(load(args)), sep="\n")
    else:
        # run_all.py runs this too: check the join of two programs.
        lines = load([])
        lines["one"] = {1: 0, 2: 3}
        assert list(report(lines))[0].split() == ["1", "of", "2", "50.0%", "one"]
