"""Validation des entrées et salaire brut (heures normales et supplémentaires)."""

STANDARD_HOURS = 40
OT1_LIMIT = 48
MAX_HOURS = 60
OT1_RATE = 1.25
OT2_RATE = 1.50
MIN_RATE = 10.0
MAX_RATE = 500.0


def validate_hours(hours: float) -> float:
    """REQ-001 : 0 <= heures <= 60, sinon ValueError."""
    if hours < 0 or hours > MAX_HOURS:
        raise ValueError(f"heures hors domaine : {hours}")
    return hours


def validate_rate(rate: float) -> float:
    """REQ-002 : 10.0 <= taux horaire <= 500.0, sinon ValueError."""
    if rate < MIN_RATE or rate > MAX_RATE:
        raise ValueError(f"taux horaire hors domaine : {rate}")
    return rate


def overtime_split(hours: float) -> tuple[float, float, float]:
    """Découpe les heures en (normales, sup. à 25 %, sup. à 50 %)."""
    validate_hours(hours)
    normal = min(hours, STANDARD_HOURS)
    ot1 = max(0.0, min(hours, OT1_LIMIT) - STANDARD_HOURS)
    ot2 = max(0.0, hours - OT1_LIMIT)
    return normal, ot1, ot2


def gross_pay(hours: float, rate: float) -> float:
    """REQ-003/004/005 : brut = normales*taux + sup1*taux*1.25 + sup2*taux*1.5."""
    validate_rate(rate)
    normal, ot1, ot2 = overtime_split(hours)
    return normal * rate + ot1 * rate * OT1_RATE + ot2 * rate * OT2_RATE
