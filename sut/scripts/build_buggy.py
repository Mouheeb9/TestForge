"""Génère sut/v1_buggy depuis sut/reference en injectant les 12 bugs de bugs.yaml.

Usage : python sut/scripts/build_buggy.py [--check]
"""

from __future__ import annotations

import sys

from bugs import BUGGY, REFERENCE, copy_tree, inject, line_of, load_bugs


def main() -> int:
    bugs = load_bugs()
    copy_tree(REFERENCE, BUGGY)
    for b in bugs:
        inject(BUGGY, b)
    bad = 0
    for b in bugs:
        actual = line_of(BUGGY, b)
        flag = "OK " if actual == b["line"] else "BAD"
        bad += actual != b["line"]
        print(f"{flag} {b['id']:6s} {b['file']}:{actual} (bugs.yaml: {b['line']})")
    print(f"v1_buggy générée : {len(bugs)} bugs injectés ; lignes incohérentes : {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
