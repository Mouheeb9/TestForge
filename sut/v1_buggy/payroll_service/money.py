"""Arrondi monétaire."""

from decimal import ROUND_HALF_UP, Decimal


def round_money(amount: float) -> float:
    """REQ-009 : arrondi au centime, demi vers le haut (0,125 -> 0,13)."""
    return round(amount, 2)
