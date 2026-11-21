"""Assemblage du bulletin de paie."""

from payroll_service.bonus import seniority_bonus
from payroll_service.hours import gross_pay
from payroll_service.money import round_money
from payroll_service.tax import income_tax, social_contributions


def net_pay(hours: float, rate: float, years: int) -> float:
    """REQ-010 : net = (brut + prime) - cotisations - impôt(brut + prime - cotisations)."""
    return payslip(hours, rate, years)["net"]


def average_hourly(net: float, hours: float) -> float:
    """REQ-011 : net horaire effectif ; vaut 0.0 si 0 heure travaillée."""
    if hours == 0:
        return 0.0
    return round_money(net / hours)


def payslip(hours: float, rate: float, years: int) -> dict:
    """REQ-012 : bulletin complet, tous les montants arrondis au centime."""
    base = gross_pay(hours, rate)
    bonus = seniority_bonus(base, years)
    total_gross = base + bonus
    contributions = social_contributions(total_gross)
    taxable = total_gross - contributions
    tax = income_tax(taxable)
    net = total_gross - contributions - tax
    return {
        "hours": hours,
        "rate": rate,
        "seniority_years": years,
        "base_gross": round_money(base),
        "bonus": round_money(bonus),
        "total_gross": round_money(total_gross),
        "contributions": round_money(contributions),
        "taxable": round_money(taxable),
        "income_tax": round_money(tax),
        "net": round_money(net),
        "net_hourly": average_hourly(net, hours),
    }
