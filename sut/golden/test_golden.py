"""Suite « dorée » de référence. Sert UNIQUEMENT à valider les outils (jamais donnée aux agents)."""

import pytest
from payroll_service import calc
from payroll_service.payslip import payslip

req = pytest.mark.req


@req("REQ-001")
@pytest.mark.parametrize("h", [0, 0.5, 40, 59.99, 60])
def test_hours_valid(h):
    assert calc.validate_hours(h) == h


@req("REQ-001")
@pytest.mark.parametrize("h", [-1, -0.01, 60.01, 61])
def test_hours_invalid(h):
    with pytest.raises(ValueError):
        calc.validate_hours(h)


@req("REQ-002")
@pytest.mark.parametrize("r", [10.0, 10.01, 499.99, 500.0])
def test_rate_valid(r):
    assert calc.validate_rate(r) == r


@req("REQ-002")
@pytest.mark.parametrize("r", [0, 9.99, 500.01])
def test_rate_invalid(r):
    with pytest.raises(ValueError):
        calc.validate_rate(r)


@req("REQ-003")
@pytest.mark.parametrize("h,expected", [(0, 0), (1, 20), (40, 800)])
def test_gross_normal_hours(h, expected):
    assert calc.gross_pay(h, 20) == pytest.approx(expected)


@req("REQ-004")
@pytest.mark.parametrize("h,expected", [(41, 825), (48, 1000)])
def test_gross_overtime_25(h, expected):
    assert calc.gross_pay(h, 20) == pytest.approx(expected)


@req("REQ-005")
@pytest.mark.parametrize("h,expected", [(49, 1030), (60, 1360)])
def test_gross_overtime_50(h, expected):
    assert calc.gross_pay(h, 20) == pytest.approx(expected)


@req("REQ-006")
@pytest.mark.parametrize("years,rate", [(0, 0), (1, 0), (2, 0.02), (4, 0.02), (5, 0.05), (9, 0.05), (10, 0.10), (30, 0.10)])
def test_seniority_rate(years, rate):
    assert calc.seniority_bonus_rate(years) == pytest.approx(rate)


@req("REQ-006")
def test_seniority_negative():
    with pytest.raises(ValueError):
        calc.seniority_bonus_rate(-1)


@req("REQ-007")
@pytest.mark.parametrize("gross,expected", [(0, 0), (1000, 91.8), (2000, 183.6), (3000, 183.6)])
def test_contributions_capped(gross, expected):
    assert calc.social_contributions(gross) == pytest.approx(expected)


@req("REQ-008")
@pytest.mark.parametrize("taxable,expected", [(-5, 0), (0, 0), (500, 0), (1000, 75), (2000, 325), (3000, 675)])
def test_income_tax(taxable, expected):
    assert calc.income_tax(taxable) == pytest.approx(expected)


@req("REQ-009")
@pytest.mark.parametrize("x,expected", [(0.125, 0.13), (2.675, 2.68), (1.004, 1.0), (10, 10.0)])
def test_round_money(x, expected):
    assert calc.round_money(x) == expected


@req("REQ-010")
@pytest.mark.parametrize("h,r,y,net", [(40, 20, 0, 692.58), (40, 20, 5, 723.45)])
def test_net_pay(h, r, y, net):
    assert calc.net_pay(h, r, y) == net


@req("REQ-007")
def test_bonus_subject_to_contributions():
    slip = payslip(40, 20, 5)
    assert slip["contributions"] == 77.11


@req("REQ-011")
def test_average_hourly():
    assert calc.average_hourly(0, 0) == 0.0
    assert calc.average_hourly(692.58, 40) == 17.31
    assert payslip(0, 20, 0)["net_hourly"] == 0.0


@req("REQ-012")
def test_payslip_fields_rounded():
    slip = payslip(45.5, 23.37, 3)
    for key in ["base_gross", "bonus", "total_gross", "contributions", "taxable", "income_tax", "net", "net_hourly"]:
        assert key in slip
        assert round(slip[key], 2) == slip[key]


@req("REQ-013")
def test_api():
    from fastapi.testclient import TestClient
    from payroll_service.api import app

    client = TestClient(app)
    ok = client.post("/payslip", json={"hours": 40, "rate": 20, "seniority_years": 0})
    assert ok.status_code == 200 and ok.json()["net"] == 692.58
    assert client.post("/payslip", json={"hours": 61, "rate": 20}).status_code == 422
