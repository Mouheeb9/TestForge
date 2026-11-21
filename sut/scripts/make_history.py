"""Crée sut/work : copie de v1_buggy versionnée par git avec un historique SYNTHÉTIQUE au churn déséquilibré.

~80 % des commits touchent hours.py et tax.py (de quoi alimenter assess_risk : principe 4, regroupement
des défauts). Les commits ne modifient qu'une ligne de commentaire en fin de fichier : le code et les
numéros de ligne de bugs.yaml restent valides.

Usage : python sut/scripts/make_history.py [--commits 40] [--seed 7]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import subprocess
from pathlib import Path

from bugs import BUGGY, LF, WORK, copy_tree

HOT = ["payroll_service/hours.py", "payroll_service/tax.py"]
COLD = ["payroll_service/bonus.py", "payroll_service/money.py", "payroll_service/payslip.py",
        "payroll_service/api.py", "payroll_service/calc.py"]
MESSAGES_HOT = ["fix: correction calcul", "fix: cas limite", "refactor", "feat: nouvelle règle",
                "fix: regression", "chore: nettoyage"]
MESSAGES_COLD = ["refactor", "docs", "chore: nettoyage", "feat: champ supplémentaire"]


def git(*args: str, date: str | None = None) -> str:
    env = {**os.environ}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    out = subprocess.run(
        ["git", "-c", "user.name=testforge-bot", "-c", "user.email=bot@testforge.local",
         "-c", "core.autocrlf=false", "-C", str(WORK), *args],
        env=env, capture_output=True, text=True, check=True,
    )
    return out.stdout


CACHE = WORK.parent / ".work_cache"


def _stamp(commits: int, seed: int) -> str:
    """Empreinte de v1_buggy + paramètres : le cache n'est réutilisé que s'ils n'ont pas changé."""
    h = hashlib.sha256(f"{commits}:{seed}".encode())
    for f in sorted((BUGGY / "payroll_service").glob("*.py")):
        h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()


def bump(path: Path, rev: int) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines and lines[-1].startswith("# rev "):
        lines[-1] = f"# rev {rev}"
    else:
        lines.append(f"# rev {rev}")
    path.write_text(LF.join(lines) + LF, encoding="utf-8", newline=LF)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commits", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    stamp = _stamp(a.commits, a.seed)
    if (CACHE / "STAMP").exists() and (CACHE / "STAMP").read_text(encoding="utf-8") == stamp:
        copy_tree(CACHE / "work", WORK)  # historique déjà construit : copie rapide (déterministe)
        print(f"sut/work restauré depuis le cache ({a.commits + 1} commits)")
        return 0
    copy_tree(BUGGY, WORK)
    for f in HOT + COLD:
        bump(WORK / f, 0)
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "initial import payroll-service", date="2026-09-01T09:00:00")
    for i in range(1, a.commits + 1):
        hot = rng.random() < 0.8
        f = rng.choice(HOT if hot else COLD)
        bump(WORK / f, i)
        msg = rng.choice(MESSAGES_HOT if hot else MESSAGES_COLD)
        day = 1 + (i * 60) // a.commits
        git("add", "-A")
        git("commit", "-qm", f"{msg} ({Path(f).name})", date=f"2026-09-{min(day, 30):02d}T10:{i % 60:02d}:00")
    n = git("rev-list", "--count", "HEAD").strip()
    copy_tree(WORK, CACHE / "work")
    (CACHE / "STAMP").write_text(stamp, encoding="utf-8")
    print(f"sut/work créé : {n} commits")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
