"""Cotisations sociales plafonnées et impôt progressif (barème hebdomadaire)."""

CONTRIBUTION_RATE = 0.0918
CONTRIBUTION_CAP = 2000.0

# (borne inférieure, borne supérieure, taux marginal)
TAX_BRACKETS = [
    (0.0, 500.0, 0.00),
    (500.0, 1000.0, 0.15),
    (1000.0, 2000.0, 0.25),
    (2000.0, float("inf"), 0.35),
]


def social_contributions(gross: float) -> float:
    """REQ-007 : 9,18 % du brut, assiette plafonnée à 2000."""
    if gross < 0:
        raise ValueError("brut négatif")
    base = min(gross, CONTRIBUTION_CAP)
    return base * CONTRIBUTION_RATE


def income_tax(taxable: float) -> float:
    """REQ-008 : impôt progressif par tranches marginales."""
    if taxable <= 0:
        return 0.0
    tax = 0.0
    for low, high, rate in TAX_BRACKETS:
        if taxable > low:
            tax += (min(taxable, high) - low) * rate
    return tax
