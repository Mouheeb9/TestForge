"""Façade : toutes les fonctions pures de calcul de paie."""

from payroll_service.bonus import seniority_bonus, seniority_bonus_rate
from payroll_service.hours import gross_pay, overtime_split, validate_hours, validate_rate
from payroll_service.money import round_money
from payroll_service.payslip import average_hourly, net_pay, payslip
from payroll_service.tax import income_tax, social_contributions

__all__ = [
    "average_hourly", "gross_pay", "income_tax", "net_pay", "overtime_split", "payslip",
    "round_money", "seniority_bonus", "seniority_bonus_rate", "social_contributions",
    "validate_hours", "validate_rate",
]
