"""Prime d'ancienneté."""


def seniority_bonus_rate(years: int) -> float:
    """REQ-006 : <2 ans : 0 % ; [2,5[ : 2 % ; [5,10[ : 5 % ; >=10 : 10 %. Années négatives : ValueError."""
    if years < 0:
        raise ValueError("ancienneté négative")
    if years >= 10:
        return 0.10
    if years >= 5:
        return 0.05
    if years >= 2:
        return 0.02
    return 0.0


def seniority_bonus(base: float, years: int) -> float:
    """Montant de la prime = brut de base x taux de prime."""
    return base * seniority_bonus_rate(years)
