#!/usr/bin/env python3
"""The daily release's version and its notes, from the commits since the last release.

A subject that is a conventional commit, `<type>[(scope)][!]: <description>`,
with a `!` or a `BREAKING CHANGE:` footer in its body, is a breaking change.

- With no release yet: 0.1.0.
- Before 1.0: a breaking change bumps the minor version; anything else, the
  patch. A daily release never reaches 1.0.0.
- From 1.0: breaking: major; `feat`: minor; anything else: patch.

Usage:

  release_version.py next --last VERSION|'' --log FILE
  release_version.py notes --log FILE

FILE is `git log --format=%s%x1f%b%x1e <last tag>..<commit>`.
"""

import argparse
from dataclasses import dataclass
import re
import sys

TITLE = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^()\s][^()]*)\))?(?P<bang>!)?: (?P<desc>\S.*)$")
LEVEL = re.compile(r"^\[(?:low|medium|high)\] ")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
FIRST = "0.1.0"


@dataclass
class Commit:
    subject: str
    body: str = ""

    def parsed(self):
        return TITLE.match(self.subject)

    def breaking(self):
        m = self.parsed()
        return bool(m and m["bang"]) or bool(BREAKING_FOOTER.search(self.body))


def parse_version(text):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text)
    if not m:
        raise ValueError(f"not <major>.<minor>.<patch>: {text}")
    return tuple(int(x) for x in m.groups())


def next_version(last, commits):
    if not last:
        return FIRST
    major, minor, patch = parse_version(last)
    breaking = any(c.breaking() for c in commits)
    if major == 0:
        bumped = (0, minor + 1, 0) if breaking else (0, minor, patch + 1)
    elif breaking:
        bumped = (major + 1, 0, 0)
    elif any((m := c.parsed()) and m["type"] == "feat" for c in commits):
        bumped = (major, minor + 1, 0)
    else:
        bumped = (major, minor, patch + 1)
    return "%d.%d.%d" % bumped


def release_notes(commits):
    groups = {"Breaking changes": [], "Features": [], "Fixes": [], "Other changes": []}
    for c in commits:
        # The pull request's own commits follow a merge commit.
        if c.subject.startswith("Merge pull request "):
            continue
        m = c.parsed()
        if not m:
            groups["Other changes"].append(c.subject)
            continue
        line = LEVEL.sub("", m["desc"])
        if m["scope"]:
            line = f"**{m['scope']}:** {line}"
        if c.breaking():
            groups["Breaking changes"].append(line)
        elif m["type"] == "feat":
            groups["Features"].append(line)
        elif m["type"] == "fix":
            groups["Fixes"].append(line)
        else:
            groups["Other changes"].append(c.subject)
    out = []
    for title, lines in groups.items():
        if lines:
            out += [f"### {title}", ""] + [f"- {line}" for line in lines] + [""]
    return "\n".join(out) if out else "No changes.\n"


def read_log(path):
    commits = []
    for record in open(path, encoding="utf-8").read().split("\x1e"):
        record = record.strip("\n")
        if not record.strip():
            continue
        subject, _, body = record.partition("\x1f")
        commits.append(Commit(subject.strip(), body.strip()))
    return commits


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("next")
    sp.add_argument("--last", required=True)
    sp.add_argument("--log", required=True)
    sub.add_parser("notes").add_argument("--log", required=True)
    a = p.parse_args(argv)
    if a.cmd == "next":
        print(next_version(a.last, read_log(a.log)))
        return 0
    sys.stdout.write(release_notes(read_log(a.log)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
