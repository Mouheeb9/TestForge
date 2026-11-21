"""Utilitaires partagés : lecture de bugs.yaml, injection / correction d'un bug dans un répertoire."""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

import yaml

SUT = Path(__file__).resolve().parent.parent
REFERENCE = SUT / "reference"
BUGGY = SUT / "v1_buggy"
WORK = SUT / "work"
LF = chr(10)  # fins de ligne Unix, même sous Windows


def load_bugs() -> list[dict]:
    return yaml.safe_load((SUT / "bugs.yaml").read_text(encoding="utf-8"))["bugs"]


def get_bug(bug_id: str) -> dict:
    for b in load_bugs():
        if b["id"] == bug_id:
            return b
    raise KeyError(f"bug inconnu : {bug_id}")


def substitute(root: Path, bug: dict, src_key: str, dst_key: str) -> None:
    path = root / bug["file"]
    text = path.read_text(encoding="utf-8")
    n = text.count(bug[src_key])
    if n != 1:
        raise RuntimeError(f"{bug['id']}: extrait `{src_key}` trouvé {n} fois dans {path}")
    path.write_text(text.replace(bug[src_key], bug[dst_key]), encoding="utf-8", newline=LF)


def inject(root: Path, bug: dict) -> None:
    substitute(root, bug, "fixed", "buggy")


def fix(root: Path, bug: dict) -> None:
    substitute(root, bug, "buggy", "fixed")


def _force_writable(func, path, _exc):  # git rend ses objets en lecture seule sous Windows
    os.chmod(path, stat.S_IWRITE)
    func(path)


def rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onerror=_force_writable)


def copy_tree(src: Path, dst: Path) -> None:
    rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def line_of(root: Path, bug: dict) -> int:
    """Première ligne (1-indexée) de l'extrait buggé dans ``root``."""
    text = (root / bug["file"]).read_text(encoding="utf-8")
    idx = text.index(bug["buggy"])
    snippet_first = bug["buggy"].lstrip("\n")
    lead = len(bug["buggy"]) - len(snippet_first)
    return text.count("\n", 0, idx + lead) + 1
