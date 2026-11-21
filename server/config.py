"""Chemins et paramètres partagés du serveur (surchargeables par variables d'environnement)."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def artifacts_dir() -> Path:
    p = Path(os.environ.get("TF_ARTIFACTS", PROJECT_ROOT / "artifacts"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def sut_dir() -> Path:
    return Path(os.environ.get("TF_SUT", PROJECT_ROOT / "sut"))


def requirements_path() -> Path:
    return Path(os.environ.get("TF_REQUIREMENTS", sut_dir() / "requirements.md"))


def target_dir() -> Path:
    """Version du SUT testée par défaut (v1_buggy, ou work/ après apply_fix)."""
    if os.environ.get("TF_TARGET"):
        return Path(os.environ["TF_TARGET"])
    work = sut_dir() / "work"
    return work if (work / "payroll_service").exists() else sut_dir() / "v1_buggy"


def resolve(path: str | Path | None, default: Path) -> Path:
    """Résout un chemin donné par un agent (relatif à la racine du projet)."""
    if not path:
        return default
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p
