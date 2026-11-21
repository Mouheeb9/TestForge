"""Oracle de spécification : modèle exécutable des exigences REQ-001…013 écrit par le testeur À PARTIR DU
TEXTE de sut/requirements.md (jamais à partir du code du SUT).

Utilisé uniquement par la politique « scripted » (testeur expert déterministe) pour calculer les résultats
attendus des cas de test. Un LLM, lui, lit le texte des exigences.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

RAISES = {"raises": "ValueError"}


def hours_ok(h: float) -> bool:  # REQ-001
    return 0 <= h <= 60


def rate_ok(r: float) -> bool:  # REQ-002
    return 10.0 <= r <= 500.0


def gross(h: float, r: float) -> float:  # REQ-003/004/005
    return min(h, 40) * r + max(0, min(h, 48) - 40) * r * 1.25 + max(0, h - 48) * r * 1.5


def bonus_rate(y: int) -> float:  # REQ-006
    return 0.10 if y >= 10 else 0.05 if y >= 5 else 0.02 if y >= 2 else 0.0


def contributions(g: float) -> float:  # REQ-007
    return min(g, 2000.0) * 0.0918


def tax(t: float) -> float:  # REQ-008
    if t <= 0:
        return 0.0
    out = 0.0
    for lo, hi, rate in [(0, 500, 0), (500, 1000, 0.15), (1000, 2000, 0.25), (2000, float("inf"), 0.35)]:
        if t > lo:
            out += (min(t, hi) - lo) * rate
    return out


def money(x: float) -> float:  # REQ-009
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def payslip(h: float, r: float, y: int) -> dict[str, float]:  # REQ-010/011/012
    base = gross(h, r)
    bonus = base * bonus_rate(y)
    total = base + bonus
    c = contributions(total)
    taxable = total - c
    t = tax(taxable)
    net = total - c - t
    return {"base_gross": money(base), "bonus": money(bonus), "total_gross": money(total),
            "contributions": money(c), "taxable": money(taxable), "income_tax": money(t), "net": money(net),
            "net_hourly": 0.0 if h == 0 else money(net / h)}
