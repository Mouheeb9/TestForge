"""Simule la correction d'UN bug dans sut/work (test de confirmation) et la commite.

Usage :
  python sut/scripts/apply_fix.py DEF-3      # corrige DEF-3 dans sut/work (crée work si absent)
  python sut/scripts/apply_fix.py ALL        # corrige les 12 bugs (version candidate 1.1)
  python sut/scripts/apply_fix.py --reset    # recrée sut/work (tous les bugs actifs)
  python sut/scripts/apply_fix.py --list
"""

from __future__ import annotations

import argparse
import sys

import make_history
from bugs import WORK, fix, get_bug, load_bugs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("defect_id", nargs="?")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    if a.list:
        for b in load_bugs():
            print(f"{b['id']:6s} {b['req_id']} {b['file']}:{b['line']} {b['description']}")
        return 0
    if a.reset or not (WORK / ".git").exists():
        make_history.main([])
    if not a.defect_id:
        return 0
    if a.defect_id.upper() == "ALL":  # version candidate : tous les bugs injectés corrigés, un seul commit
        done = []
        for b in load_bugs():
            try:
                fix(WORK, b)
                done.append(b["id"])
            except RuntimeError:
                pass  # déjà corrigé
        make_history.git("add", "-A")
        make_history.git("commit", "-qm", f"fix: version 1.1, correctifs {', '.join(done)}")
        print(f"{len(done)} défauts corrigés dans sut/work et commités : {', '.join(done)}")
        return 0
    bug = get_bug(a.defect_id)
    try:
        fix(WORK, bug)
    except RuntimeError:
        print(f"{bug['id']} déjà corrigé (ou extrait introuvable) dans sut/work")
        return 1
    make_history.git("add", "-A")
    make_history.git("commit", "-qm", f"fix({bug['id']}): {bug['description']}")
    print(f"{bug['id']} corrigé dans sut/work/{bug['file']} et commité")
    return 0


if __name__ == "__main__":
    sys.exit(main())
