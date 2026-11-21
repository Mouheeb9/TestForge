"""Modèle de données (pydantic) : les produits d'activité du processus de test du cours.

Requirement -> TestCondition -> TestCase -> RunResult -> Defect -> Metrics.
Le modèle ``Defect`` reprend la chaîne du cours : erreur (humaine) -> défaut (dans le code)
-> défaillance (observée à l'exécution) -> effet (sur l'utilisateur).
"""

from __future__ import annotations

import json
import re
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from server import config

Profile = Literal["low", "standard", "critical"]
Criticality = Literal["low", "standard", "critical"]


class Requirement(BaseModel):
    id: str = Field(pattern=r"^(REQ|US)-\d{3}$")
    text: str
    criticality: Criticality = "standard"
    kind: Literal["requirement", "user_story"] = "requirement"


class TestCondition(BaseModel):
    __test__ = False
    id: str
    req_id: str
    description: str
    priority: int = Field(default=2, ge=1, le=3, description="1 = haute, 3 = basse")
    technique_hint: str | None = None


class Technique(str, Enum):
    boundary = "boundary"
    equivalence = "equivalence"
    decision_table = "decision_table"
    pairwise = "pairwise"
    property = "property"
    example = "example"
    exploratory = "exploratory"


class TestCase(BaseModel):
    __test__ = False  # pas une classe de test pytest
    """Un cas de test concret. ``expected`` est soit une valeur, soit ``{"raises": "ValueError"}``."""

    id: str
    req_ids: list[str] = Field(default_factory=list)
    technique: Technique = Technique.example
    target: str = Field(description="Fonction appelée, ex. 'payroll_service.hours.gross_pay'")
    inputs: dict[str, Any] = Field(default_factory=dict)
    expected: Any = None
    tolerance: float | None = Field(default=None, description="Tolérance absolue pour les flottants")
    field: str | None = Field(default=None, description="Clé à comparer si le résultat est un dict")
    priority: int = Field(default=2, ge=1, le=3)
    description: str = ""


class TestOutcome(BaseModel):
    __test__ = False
    nodeid: str
    outcome: Literal["passed", "failed", "error", "skipped"]
    duration: float = 0.0
    req_ids: list[str] = Field(default_factory=list)
    message: str = ""


class RunResult(BaseModel):
    suite: str
    target: str
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    duration: float = 0.0
    tests: list[TestOutcome] = Field(default_factory=list)

    @property
    def total(self) -> int:
        return self.passed + self.failed + self.errors + self.skipped


class Severity(str, Enum):
    minor = "minor"
    major = "major"
    critical = "critical"


class Defect(BaseModel):
    id: str
    title: str
    req_id: str | None = None
    error_origin: str = Field(default="", description="Erreur humaine à l'origine (ex. user story ambiguë)")
    fault_location: str = Field(default="", description="Défaut : fichier:ligne dans le code")
    failure_observed: str = Field(default="", description="Défaillance observée (test rouge, sortie fausse)")
    effect: str = Field(default="", description="Effet sur l'utilisateur / le métier")
    severity: Severity = Severity.major
    status: Literal["open", "fixed", "confirmed", "rejected"] = "open"
    test_nodeid: str | None = None


class Metrics(BaseModel):
    line_coverage: float | None = None
    branch_coverage: float | None = None
    mutation_score: float | None = None
    req_coverage: float | None = None
    tests_total: int | None = None
    tests_failed: int | None = None
    open_critical_defects: int = 0
    open_defects: int = 0


# --------------------------------------------------------------------- parsing

_REQ_LINE = re.compile(r"^\s*((?:REQ|US)-\d{3})\s*:\s*(?:\[(low|standard|critical)\]\s*)?(.+?)\s*$")


def parse_requirements(text: str) -> list[Requirement]:
    """Parse le format ``REQ-xxx: [criticité] texte`` (une exigence par ligne)."""
    out = []
    for line in text.splitlines():
        m = _REQ_LINE.match(line)
        if not m:
            continue
        rid, crit, body = m.groups()
        out.append(Requirement(id=rid, text=body, criticality=crit or "standard",
                               kind="user_story" if rid.startswith("US-") else "requirement"))
    return out


def load_requirements(path: Path | None = None) -> list[Requirement]:
    p = path or config.requirements_path()
    return parse_requirements(p.read_text(encoding="utf-8"))


# ------------------------------------------------------------------- artefacts

def artifact_path(name: str) -> Path:
    p = config.artifacts_dir() / name
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def save_json(name: str, data: Any) -> Path:
    """Écrit un artefact JSON (modèles pydantic acceptés) dans ``artifacts/``."""
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")
    elif isinstance(data, list):
        data = [d.model_dump(mode="json") if isinstance(d, BaseModel) else d for d in data]
    p = artifact_path(name)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8", newline="\n")
    return p


def load_json(name: str, default: Any = None) -> Any:
    p = config.artifacts_dir() / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def save_text(name: str, text: str) -> Path:
    p = artifact_path(name)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p
