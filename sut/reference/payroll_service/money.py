"""Arrondi monétaire."""

from decimal import ROUND_HALF_UP, Decimal


def round_money(amount: float) -> float:
    """REQ-009 : arrondi au centime, demi vers le haut (0,125 -> 0,13)."""
    return float(Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
